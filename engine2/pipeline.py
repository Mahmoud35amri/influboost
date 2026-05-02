"""Engine 2 CLI entrypoint.

Usage (single file):
    python -m engine2.pipeline \\
        --input data/profiles/sample_tn.json \\
        --output-sentiment data/sentiment/sample_tn.json \\
        --output-authenticity data/authenticity/sample_tn.json \\
        [--cache .cache/engine2.sqlite] \\
        [--mock]

Usage (batch — wires Engine 1 output dir into Engine 2):
    python -m engine2.pipeline --batch \\
        --input-dir "engine 1/output" \\
        --output-dir "engine2/output" \\
        [--cache .cache/engine2.sqlite] \\
        [--mock]

Batch mode writes two files per influencer to <output-dir>:
    {username}_{platform}_sentiment.json
    {username}_{platform}_authenticity.json

Exit codes:
    0  success (single file or at least one batch profile succeeded)
    1  input validation failure (missing file, no profiles found, all batch failed)
    2  model-load failure
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import InfluencerProfile, to_json, from_json

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger("engine2.pipeline")


# ── Mock mode ─────────────────────────────────────────────────────────────────

def _mock_sentiment(profile: InfluencerProfile):
    """Return deterministic InfluencerSentiment without loading any model."""
    from models import InfluencerSentiment, SentimentResult

    post_results = [
        SentimentResult(
            text_id=post.post_id,
            text_snippet=post.text[:100],
            sentiment_score=0.5,
            sentiment_label="positive",
            text_kind="post",
            confidence=0.9,
            language_detected="arabic",
        )
        for post in profile.posts
    ]
    comment_results = [
        SentimentResult(
            text_id=c.comment_id,
            text_snippet=c.text[:100],
            sentiment_score=0.3,
            sentiment_label="positive",
            text_kind="comment",
            parent_post_id=post.post_id,
            confidence=0.85,
            language_detected="arabic",
        )
        for post in profile.posts
        for c in post.comments
    ]
    return InfluencerSentiment(
        username=profile.username,
        platform=profile.platform,
        avg_post_sentiment=0.5,
        avg_comment_sentiment=0.3,
        sentiment_consistency=0.1,
        darija_ratio=0.5,
        post_sentiments=post_results,
        comment_sentiments=comment_results,
    )


def _mock_authenticity(profile: InfluencerProfile):
    from models import AuthenticityReport
    return AuthenticityReport(
        username=profile.username,
        platform=profile.platform,
        fake_comment_ratio=0.0,
        suspicious_comment_count=0,
        total_comments=sum(len(p.comments) for p in profile.posts),
        rules_applied=["mock"],
        rules_skipped=[],
        per_post_ratios={p.post_id: 0.0 for p in profile.posts},
    )


def _mock_funnel(profile: InfluencerProfile):
    from models import FunnelReport
    total = sum(len(p.comments) for p in profile.posts)
    return FunnelReport(
        username=profile.username,
        platform=profile.platform,
        bufo_ratio=0.0,
        mufo_ratio=0.0,
        tufo_ratio=1.0,
        complaint_ratio=0.0,
        off_topic_ratio=0.0,
        none_ratio=0.0,
        buy_intent_score=0.0,
        total_comments_classified=total,
        rules_only_count=total,
        model_fallback_count=0,
        per_post_funnel={p.post_id: {"TUFO": 1.0} for p in profile.posts},
        top_bufo_examples=[],
        top_mufo_examples=[],
        top_complaint_examples=[],
        lexicon_version="mock",
    )


# ── Core run ──────────────────────────────────────────────────────────────────

def run_engine2(
    profile: InfluencerProfile,
    output_sentiment: str,
    output_authenticity: str,
    output_funnel: str,
    cache_db: str | None = None,
    mock: bool = False,
) -> None:
    """Run Engine 2 for a single profile and write output JSON files."""
    if mock:
        logger.info("Mock mode — skipping model loads.")
        sentiment = _mock_sentiment(profile)
        authenticity = _mock_authenticity(profile)
        funnel = _mock_funnel(profile)
    else:
        try:
            from .aggregator import aggregate
        except ImportError:
            from engine2.aggregator import aggregate  # type: ignore[no-redef]

        try:
            logger.info("Running Engine 2 for @%s (%s)…", profile.username, profile.platform)
            sentiment, authenticity, funnel = aggregate(
                profile,
                country=profile.country,
                cache_db=cache_db,
            )
        except Exception as exc:
            logger.error("Model error: %s", exc)
            sys.exit(2)

    os.makedirs(os.path.dirname(output_sentiment) or ".", exist_ok=True)
    os.makedirs(os.path.dirname(output_authenticity) or ".", exist_ok=True)
    os.makedirs(os.path.dirname(output_funnel) or ".", exist_ok=True)

    to_json(sentiment, output_sentiment)
    to_json(authenticity, output_authenticity)
    to_json(funnel, output_funnel)

    logger.info("Sentiment    → %s", output_sentiment)
    logger.info("Authenticity → %s", output_authenticity)
    logger.info("Funnel       → %s", output_funnel)
    logger.info(
        "avg_post_sentiment=%.3f  darija_ratio=%.2f  fake_comment_ratio=%.3f  "
        "buy_intent=%.3f  bufo=%.3f  mufo=%.3f",
        sentiment.avg_post_sentiment,
        sentiment.darija_ratio,
        authenticity.fake_comment_ratio,
        funnel.buy_intent_score,
        funnel.bufo_ratio,
        funnel.mufo_ratio,
    )


# ── Batch mode ────────────────────────────────────────────────────────────────

def _list_profile_files(input_dir: str) -> list[str]:
    """Mirror of engine3.cli._list_influencer_files — keep filters in sync."""
    if not os.path.isdir(input_dir):
        return []
    files = []
    for name in os.listdir(input_dir):
        if not name.endswith(".json"):
            continue
        if name.startswith("brand_") or name == "admin_state.json":
            continue
        if "_instagram." in name or "_tiktok." in name:
            files.append(name)
    return sorted(files)


def run_batch(
    input_dir: str,
    output_dir: str,
    cache_db: str | None = None,
    mock: bool = False,
) -> tuple[int, int]:
    """Run Engine 2 over every influencer profile in input_dir.

    Returns (success_count, failure_count).
    """
    files = _list_profile_files(input_dir)
    if not files:
        logger.error("No influencer profile JSONs found in %s", input_dir)
        return 0, 0

    os.makedirs(output_dir, exist_ok=True)

    successes = 0
    failures = 0
    for name in files:
        in_path = os.path.join(input_dir, name)
        try:
            profile = from_json(InfluencerProfile, in_path)
        except Exception as exc:
            logger.error("SKIP %s: invalid InfluencerProfile JSON: %s", name, exc)
            failures += 1
            continue

        if not profile.username or not profile.platform:
            logger.error("SKIP %s: missing username/platform", name)
            failures += 1
            continue

        stem = f"{profile.username}_{profile.platform}"
        out_sent = os.path.join(output_dir, f"{stem}_sentiment.json")
        out_auth = os.path.join(output_dir, f"{stem}_authenticity.json")
        out_funnel = os.path.join(output_dir, f"{stem}_funnel.json")

        try:
            run_engine2(
                profile=profile,
                output_sentiment=out_sent,
                output_authenticity=out_auth,
                output_funnel=out_funnel,
                cache_db=cache_db,
                mock=mock,
            )
            successes += 1
        except SystemExit:
            # run_engine2 calls sys.exit(2) on model error — re-raise to abort batch
            raise
        except Exception as exc:
            logger.error("FAIL %s: %s", name, exc)
            failures += 1

    logger.info("Batch done — %d succeeded, %d failed (out: %s)", successes, failures, output_dir)
    return successes, failures


# ── CLI ───────────────────────────────────────────────────────────────────────

def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Engine 2: NLP sentiment + authenticity pipeline"
    )
    parser.add_argument(
        "--batch", action="store_true",
        help="Process every InfluencerProfile JSON in --input-dir; write to --output-dir"
    )
    parser.add_argument("--input", help="Path to InfluencerProfile JSON (single-file mode)")
    parser.add_argument("--output-sentiment", dest="output_sentiment",
                        help="Output InfluencerSentiment JSON path (single-file mode)")
    parser.add_argument("--output-authenticity", dest="output_authenticity",
                        help="Output AuthenticityReport JSON path (single-file mode)")
    parser.add_argument("--output-funnel", dest="output_funnel",
                        help="Output FunnelReport JSON path (single-file mode)")
    parser.add_argument("--input-dir", dest="input_dir",
                        help="Directory of InfluencerProfile JSONs (batch mode)")
    parser.add_argument("--output-dir", dest="output_dir",
                        help="Directory for {username}_{platform}_sentiment|authenticity.json (batch mode)")
    parser.add_argument("--cache", default=None, dest="cache_db", help="SQLite cache path")
    parser.add_argument(
        "--mock", action="store_true",
        help="Return deterministic results without loading models (CI gate)"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)

    if args.batch:
        if not args.input_dir or not args.output_dir:
            logger.error("Batch mode requires --input-dir and --output-dir")
            sys.exit(1)
        successes, failures = run_batch(
            input_dir=args.input_dir,
            output_dir=args.output_dir,
            cache_db=args.cache_db,
            mock=args.mock,
        )
        if successes == 0:
            sys.exit(1)
        return

    # Single-file mode
    if (
        not args.input
        or not args.output_sentiment
        or not args.output_authenticity
        or not args.output_funnel
    ):
        logger.error(
            "Single-file mode requires --input, --output-sentiment, "
            "--output-authenticity, --output-funnel. "
            "Use --batch with --input-dir/--output-dir for batch processing."
        )
        sys.exit(1)

    if not os.path.exists(args.input):
        logger.error("Input file not found: %s", args.input)
        sys.exit(1)

    try:
        profile = from_json(InfluencerProfile, args.input)
    except Exception as exc:
        logger.error("Invalid InfluencerProfile JSON: %s", exc)
        sys.exit(1)

    if not profile.username or not profile.platform:
        logger.error("InfluencerProfile missing required fields: username, platform")
        sys.exit(1)

    run_engine2(
        profile=profile,
        output_sentiment=args.output_sentiment,
        output_authenticity=args.output_authenticity,
        output_funnel=args.output_funnel,
        cache_db=args.cache_db,
        mock=args.mock,
    )


if __name__ == "__main__":
    main()
