"""Aggregator — post list → InfluencerSentiment + AuthenticityReport.

Consumes an InfluencerProfile + per-text SentimentResults and produces the
two output objects consumed by Engine 3.

Math (from engine2-plan-v2.md §5.5):
  avg_post_sentiment    = mean(post_sentiment_score for post in posts)
  avg_comment_sentiment = mean over posts of mean over comments
                          (equal-post weighting so viral posts don't dominate)
  sentiment_consistency = stdev(post_sentiment_score) — lower = more consistent
  darija_ratio          = # posts with lang in {DARIJA_AR, DARIJA_ARABIZI} / N
"""
from __future__ import annotations

import math
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import (
    InfluencerProfile,
    InfluencerSentiment,
    AuthenticityReport,
    FunnelReport,
    SentimentResult,
)
from .authenticity import analyze as analyze_authenticity
from .intent import analyze as analyze_intent
from .lang_detect import Language
from .sentiment import classify_batch

_DARIJA_LANGS = {Language.DARIJA_AR.value, Language.DARIJA_ARABIZI.value}


def _stdev(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    variance = sum((v - mean) ** 2 for v in values) / (n - 1)
    return math.sqrt(variance)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def aggregate(
    profile: InfluencerProfile,
    country: str = "",
    weighted: bool = False,
    cache_db: str | None = None,
    skip_cache: bool = False,
) -> tuple[InfluencerSentiment, AuthenticityReport, FunnelReport]:
    """Run sentiment + authenticity + funnel-intent for a full influencer profile.

    Args:
        profile: InfluencerProfile from Engine 1.
        country: ISO-2 code — overrides profile.country if provided.
        weighted: If True, weight per-post comment sentiment by log10(likes+10).
        cache_db: Path to SQLite cache file.
        skip_cache: Bypass cache (for benchmarking).

    Returns:
        (InfluencerSentiment, AuthenticityReport, FunnelReport)
    """
    resolved_country = country or profile.country

    # ── 1. Collect all texts to classify ──────────────────────────────────────
    post_items: list[tuple[str, str]] = []   # (text, text_id)
    comment_items: list[tuple[str, str]] = []

    for post in profile.posts:
        post_items.append((post.text, post.post_id))
        for comment in post.comments:
            comment_items.append((comment.text, comment.comment_id))

    # ── 2. Classify in batch ───────────────────────────────────────────────────
    post_results: list[SentimentResult] = []
    comment_results: list[SentimentResult] = []

    if post_items:
        post_results = classify_batch(
            post_items,
            country=resolved_country,
            text_kind="post",
            cache_db=cache_db,
            skip_cache=skip_cache,
        )

    if comment_items:
        # Build parent_post_id mapping: comment_id → post_id
        comment_to_post: dict[str, str] = {}
        for post in profile.posts:
            for c in post.comments:
                comment_to_post[c.comment_id] = post.post_id

        comment_results = classify_batch(
            comment_items,
            country=resolved_country,
            text_kind="comment",
            cache_db=cache_db,
            skip_cache=skip_cache,
        )
        # Patch parent_post_id onto each comment result
        from dataclasses import replace
        comment_results = [
            replace(r, parent_post_id=comment_to_post.get(r.text_id, ""))
            for r in comment_results
        ]

    # ── 3. Compute aggregate metrics ──────────────────────────────────────────
    post_scores = [r.sentiment_score for r in post_results]
    avg_post_sentiment = _mean(post_scores)
    sentiment_consistency = _stdev(post_scores)

    # Per-post average comment sentiment, then mean across posts
    comment_by_post: dict[str, list[SentimentResult]] = {p.post_id: [] for p in profile.posts}
    for r in comment_results:
        if r.parent_post_id in comment_by_post:
            comment_by_post[r.parent_post_id].append(r)

    per_post_comment_means: list[float] = []
    for post in profile.posts:
        post_comments = comment_by_post.get(post.post_id, [])
        if not post_comments:
            continue  # posts with zero comments are skipped per spec
        if weighted:
            import math as _math
            weight = _math.log10(post.likes + 10)
            weighted_sum = sum(r.sentiment_score * weight for r in post_comments)
            per_post_comment_means.append(weighted_sum / (len(post_comments) * weight))
        else:
            per_post_comment_means.append(_mean([r.sentiment_score for r in post_comments]))

    avg_comment_sentiment = _mean(per_post_comment_means)

    # Darija ratio: fraction of posts whose detected language is Darija
    darija_count = sum(
        1 for r in post_results if r.language_detected in _DARIJA_LANGS
    )
    darija_ratio = darija_count / len(post_results) if post_results else 0.0

    # Comment Darija ratio: fraction of audience comments in Darija
    comment_darija_count = sum(
        1 for r in comment_results if r.language_detected in _DARIJA_LANGS
    )
    comment_darija_ratio = comment_darija_count / len(comment_results) if comment_results else 0.0

    # ── 4. Funnel-intent classification (rules + Atlas-Chat fallback) ─────────
    # Runs BEFORE InfluencerSentiment is built so we can stamp intent_label
    # onto each comment SentimentResult for downstream consumers.
    funnel, per_comment_intent = analyze_intent(profile)

    # Funnel stage → engine 3's collapsed vocabulary. BUFO is the only stage
    # that maps to "high" buy-intent; MUFO (info-seeking) is "medium". TUFO
    # (affinity), complaints, off-topic, and unclassified all map to "no".
    _CONVERSION_LABEL_BY_STAGE = {
        "BUFO": "high",
        "MUFO": "medium",
    }

    from dataclasses import replace
    stamped: list[SentimentResult] = []
    for r in comment_results:
        label, conf, source = per_comment_intent.get(r.text_id, ("", 0.0, ""))
        stamped.append(replace(
            r,
            intent_label=label,
            intent_confidence=round(conf, 4),
            intent_source=source,
            conversion_intent_label=_CONVERSION_LABEL_BY_STAGE.get(label, "no" if label else ""),
        ))
    comment_results = stamped

    sentiment = InfluencerSentiment(
        username=profile.username,
        platform=profile.platform,
        avg_post_sentiment=round(avg_post_sentiment, 4),
        avg_comment_sentiment=round(avg_comment_sentiment, 4),
        sentiment_consistency=round(sentiment_consistency, 4),
        darija_ratio=round(darija_ratio, 4),
        comment_darija_ratio=round(comment_darija_ratio, 4),
        post_sentiments=post_results,
        comment_sentiments=comment_results,
    )

    # ── 5. Authenticity heuristics (no model calls) ────────────────────────────
    authenticity = analyze_authenticity(profile)

    return sentiment, authenticity, funnel
