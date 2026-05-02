"""Engine 3 CLI.

Examples:
    python -m engine3.cli score-all
    python -m engine3.cli score-all --profile tunisia_ramadan
    python -m engine3.cli score-one --username saadlamjarred1 --platform instagram --target-country MA
"""
import argparse
import json
import os
import sys
from dataclasses import asdict

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import (
    InfluencerProfile,
    InfluencerSentiment,
    AuthenticityReport,
    FunnelReport,
    from_json,
)

from .scorer import score_one
from .weights import list_profiles


ENGINE1_OUTPUT = "engine 1/output"
ENGINE2_OUTPUT = "engine2/output"
ENGINE3_OUTPUT = "engine3/output"


def _load_engine2_outputs(
    engine2_dir: str,
    username: str,
    platform: str,
) -> tuple[InfluencerSentiment | None, AuthenticityReport | None, FunnelReport | None]:
    """Look up Engine 2 outputs for one influencer; any of the three may be
    None if the corresponding file is missing or unreadable."""
    stem = f"{username}_{platform}"
    sent_path = os.path.join(engine2_dir, f"{stem}_sentiment.json")
    auth_path = os.path.join(engine2_dir, f"{stem}_authenticity.json")
    funnel_path = os.path.join(engine2_dir, f"{stem}_funnel.json")

    sentiment: InfluencerSentiment | None = None
    auth: AuthenticityReport | None = None
    funnel: FunnelReport | None = None
    if os.path.exists(sent_path):
        try:
            sentiment = from_json(InfluencerSentiment, sent_path)
        except Exception as e:
            print(f"  WARN failed to load {sent_path}: {e}")
    if os.path.exists(auth_path):
        try:
            auth = from_json(AuthenticityReport, auth_path)
        except Exception as e:
            print(f"  WARN failed to load {auth_path}: {e}")
    if os.path.exists(funnel_path):
        try:
            funnel = from_json(FunnelReport, funnel_path)
        except Exception as e:
            print(f"  WARN failed to load {funnel_path}: {e}")
    return sentiment, auth, funnel


def _save_result(result: dict, path: str) -> None:
    payload = {
        "score": asdict(result["score"]),
        "verdicts": result["verdicts"],
        "weakest_component": result["weakest_component"],
        "weight_profile_used": result["weight_profile_used"],
        "sentiment_available": result["sentiment_available"],
        "funnel_available": result.get("funnel_available", False),
        "engagement_confidence": result.get("engagement_confidence", "unknown"),
        "engagement_meta": result.get("engagement_meta", {}),
        "conversion_provenance": result.get("conversion_provenance", {}),
        "audience_examples": result.get("audience_examples", {}),
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def _list_influencer_files(directory: str) -> list[str]:
    if not os.path.isdir(directory):
        return []
    files = []
    for f in os.listdir(directory):
        if not f.endswith(".json"):
            continue
        if f.startswith("brand_") or f == "admin_state.json":
            continue
        if "_instagram." in f or "_tiktok." in f:
            files.append(f)
    return sorted(files)


def cmd_score_one(args) -> None:
    path = os.path.join(ENGINE1_OUTPUT, f"{args.username}_{args.platform}.json")
    if not os.path.exists(path):
        print(f"Profile file not found: {path}")
        sys.exit(1)
    profile = from_json(InfluencerProfile, path)

    sentiment, auth, funnel = (None, None, None)
    if not args.no_engine2:
        sentiment, auth, funnel = _load_engine2_outputs(
            args.engine2_dir, profile.username, profile.platform
        )

    result = score_one(
        profile,
        sentiment=sentiment,
        auth=auth,
        funnel=funnel,
        weight_profile_name=args.profile,
        target_country=args.target_country,
    )
    out = os.path.join(ENGINE3_OUTPUT, f"{args.username}_score.json")
    _save_result(result, out)
    s = result["score"]
    print(
        f"Scored @{args.username}: overall={s.overall_score:.1f} tier={s.tier} "
        f"weakest={result['weakest_component']} "
        f"(profile={result['weight_profile_used']}, sentiment={result['sentiment_available']})"
    )
    print(f"Saved -> {out}")


def cmd_score_all(args) -> None:
    files = _list_influencer_files(ENGINE1_OUTPUT)
    if not files:
        print(f"No influencer JSON files found in {ENGINE1_OUTPUT}")
        return

    summary: list[tuple[str, float, str]] = []
    for f in files:
        path = os.path.join(ENGINE1_OUTPUT, f)
        try:
            profile = from_json(InfluencerProfile, path)
        except Exception as e:
            print(f"  SKIP {f}: {e}")
            continue

        sentiment, auth, funnel = (None, None, None)
        if not args.no_engine2:
            sentiment, auth, funnel = _load_engine2_outputs(
                args.engine2_dir, profile.username, profile.platform
            )

        result = score_one(
            profile,
            sentiment=sentiment,
            auth=auth,
            funnel=funnel,
            weight_profile_name=args.profile,
            target_country=args.target_country,
        )
        out = os.path.join(ENGINE3_OUTPUT, f"{profile.username}_score.json")
        _save_result(result, out)
        s = result["score"]
        summary.append((profile.username, s.overall_score, result["weakest_component"]))
        print(
            f"  @{profile.username}: overall={s.overall_score:.1f} "
            f"tier={s.tier} weakest={result['weakest_component']}"
        )

    print(f"\nScored {len(summary)} influencers using profile '{args.profile}' -> {ENGINE3_OUTPUT}/")
    if summary:
        avg = sum(s for _, s, _ in summary) / len(summary)
        print(f"Median check: avg overall = {avg:.1f}  ", end="")
        if avg > 75:
            print("(score inflation — consider tightening weights)")
        elif avg < 30:
            print("(scores look pessimistic — check engagement bands)")
        else:
            print("(distribution looks reasonable)")


def cmd_list_profiles(args) -> None:
    print("Available cultural weight profiles:")
    for p in list_profiles():
        print(f"  - {p}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Engine 3: Influencer Scoring")
    subs = parser.add_subparsers(dest="command", required=True)

    p_one = subs.add_parser("score-one", help="Score a single influencer")
    p_one.add_argument("--username", required=True)
    p_one.add_argument("--platform", default="instagram", choices=["instagram", "tiktok"])
    p_one.add_argument("--profile", default="tunisia_default")
    p_one.add_argument("--target-country", default="")
    p_one.add_argument("--engine2-dir", default=ENGINE2_OUTPUT, dest="engine2_dir",
                       help=f"Directory of Engine 2 outputs (default: {ENGINE2_OUTPUT})")
    p_one.add_argument("--no-engine2", action="store_true", dest="no_engine2",
                       help="Ignore Engine 2 outputs; score using Engine 1 data only (degraded mode)")
    p_one.set_defaults(func=cmd_score_one)

    p_all = subs.add_parser("score-all", help="Score every influencer in engine 1/output")
    p_all.add_argument("--profile", default="tunisia_default")
    p_all.add_argument("--target-country", default="")
    p_all.add_argument("--engine2-dir", default=ENGINE2_OUTPUT, dest="engine2_dir",
                       help=f"Directory of Engine 2 outputs (default: {ENGINE2_OUTPUT})")
    p_all.add_argument("--no-engine2", action="store_true", dest="no_engine2",
                       help="Ignore Engine 2 outputs; score using Engine 1 data only (degraded mode)")
    p_all.set_defaults(func=cmd_score_all)

    p_list = subs.add_parser("profiles", help="List available cultural weight profiles")
    p_list.set_defaults(func=cmd_list_profiles)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
