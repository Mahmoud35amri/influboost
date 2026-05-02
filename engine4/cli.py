"""Engine 4 CLI.

Examples:
    python -m engine4.cli match --brand eshop
    python -m engine4.cli match --brand ishri --multi-country
    python -m engine4.cli match --brand eshop --goal awareness  # override brand.campaign_goal
    python -m engine4.cli match-all --top 5 --multi-tier
"""
import argparse
import json
import os
import sys
from dataclasses import asdict

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import (
    BrandProfile,
    InfluencerProfile,
    InfluencerScore,
    InfluencerSentiment,
    AuthenticityReport,
    FunnelReport,
    from_json,
)

from .matcher import match_brand
from .explainer import format_rejection


ENGINE1_OUTPUT = "engine 1/output"
ENGINE2_OUTPUT = "engine2/output"
ENGINE3_OUTPUT = "engine3/output"
ENGINE4_OUTPUT = "engine4/output"


# ─────────────────────────────────────────────────────────────────────
# Loaders
# ─────────────────────────────────────────────────────────────────────

def _load_engine2_outputs(
    engine2_dir: str,
    username: str,
    platform: str,
) -> tuple[InfluencerSentiment | None, FunnelReport | None]:
    """Mirror of engine3/cli.py:_load_engine2_outputs but only returns the
    pieces Engine 4 actually consumes (sentiment for volatility risk; funnel
    for buy-intent + complaint + tufo). Engine 4 does not need the
    authenticity report directly — Engine 3 already absorbed that into
    `score.authenticity_score`.
    """
    stem = f"{username}_{platform}"
    sent_path = os.path.join(engine2_dir, f"{stem}_sentiment.json")
    funnel_path = os.path.join(engine2_dir, f"{stem}_funnel.json")

    sentiment: InfluencerSentiment | None = None
    funnel: FunnelReport | None = None
    if os.path.exists(sent_path):
        try:
            sentiment = from_json(InfluencerSentiment, sent_path)
        except Exception as e:
            print(f"[engine4] WARN failed to load {sent_path}: {e}")
    if os.path.exists(funnel_path):
        try:
            funnel = from_json(FunnelReport, funnel_path)
        except Exception as e:
            print(f"[engine4] WARN failed to load {funnel_path}: {e}")
    return sentiment, funnel


def _load_influencers(engine2_dir: str = ENGINE2_OUTPUT) -> tuple[
    list[InfluencerProfile],
    dict[str, InfluencerScore],
    dict[str, FunnelReport],
    dict[str, InfluencerSentiment],
    dict[str, str],
]:
    profiles: list[InfluencerProfile] = []
    scores: dict[str, InfluencerScore] = {}
    funnel_lookup: dict[str, FunnelReport] = {}
    sentiment_lookup: dict[str, InfluencerSentiment] = {}
    eng_conf_lookup: dict[str, str] = {}

    if not os.path.isdir(ENGINE1_OUTPUT):
        return profiles, scores, funnel_lookup, sentiment_lookup, eng_conf_lookup

    for f in os.listdir(ENGINE1_OUTPUT):
        if not f.endswith(".json") or f.startswith("brand_") or f == "admin_state.json":
            continue
        if "_instagram." not in f and "_tiktok." not in f:
            continue
        try:
            p = from_json(InfluencerProfile, os.path.join(ENGINE1_OUTPUT, f))
            profiles.append(p)
        except Exception as e:
            print(f"[engine4] skip influencer {f}: {e}")
            continue

        # Pull engine 2 sentiment + funnel (best effort).
        sent, funnel = _load_engine2_outputs(engine2_dir, p.username, p.platform)
        if sent is not None:
            sentiment_lookup[p.username] = sent
        if funnel is not None:
            funnel_lookup[p.username] = funnel

    if os.path.isdir(ENGINE3_OUTPUT):
        for f in os.listdir(ENGINE3_OUTPUT):
            if not f.endswith("_score.json"):
                continue
            try:
                with open(os.path.join(ENGINE3_OUTPUT, f), encoding="utf-8") as fp:
                    data = json.load(fp)
                score = InfluencerScore(**data["score"])
                scores[score.username] = score
                conf = data.get("engagement_confidence", "unknown") or "unknown"
                eng_conf_lookup[score.username] = conf
            except Exception as e:
                print(f"[engine4] skip score {f}: {e}")

    return profiles, scores, funnel_lookup, sentiment_lookup, eng_conf_lookup


def _save_results(report: dict, path: str) -> None:
    payload = {
        "results": [
            {
                "match": asdict(r["match"]),
                "dimensions": r["dimensions"],
                "cosines": r.get("cosines", {}),
                "contributions": r.get("contributions", {}),
                "risk_components": r.get("risk_components", {}),
                "roi_tier": r["roi_tier"],
                "roi_confidence": r.get("roi_confidence", "unknown"),
                "weight_profile_used": r.get("weight_profile_used", ""),
                "dropped_signals": r.get("dropped_signals", []),
            }
            for r in report["results"]
        ],
        "total_evaluated": report["total_evaluated"],
        "total_passed_filters": report["total_passed_filters"],
        "weight_profile_used": report.get("weight_profile_used"),
        "rejected": [
            {"username": u, **rej, "message": format_rejection(rej)}
            for (u, rej) in report["rejected"]
        ],
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


# ─────────────────────────────────────────────────────────────────────
# Commands
# ─────────────────────────────────────────────────────────────────────

def cmd_match(args) -> None:
    brand_path = os.path.join(ENGINE1_OUTPUT, f"brand_{args.brand}.json")
    if not os.path.exists(brand_path):
        print(f"Brand file not found: {brand_path}")
        sys.exit(1)

    brand = from_json(BrandProfile, brand_path)
    profiles, scores, funnels, sentiments, eng_confs = _load_influencers(args.engine2_dir)
    if not profiles:
        print("No influencer profiles available.")
        return

    report = match_brand(
        brand, profiles, scores,
        top_n=args.top, min_score=args.min_score,
        multi_country=args.multi_country, multi_tier=args.multi_tier,
        funnel_lookup=funnels, sentiment_lookup=sentiments,
        engagement_confidence_lookup=eng_confs,
        goal_override=args.goal,
        role="admin",  # CLI is an admin-grade view by default
    )
    out = os.path.join(ENGINE4_OUTPUT, f"match_{args.brand}_top{args.top}.json")
    _save_results(report, out)

    print(f"\n=== Top {len(report['results'])} matches for {brand.brand_name} "
          f"(profile={report.get('weight_profile_used') or '-'}) ===")
    for i, r in enumerate(report["results"], 1):
        m = r["match"]
        conf = r.get("roi_confidence", "unknown")
        print(
            f"{i}. @{m.influencer_username} ({m.platform}): "
            f"match={m.match_score:.1f}  cultural={m.cultural_fit:.1f}  "
            f"niche={m.niche_fit:.1f}  risk={m.risk_score:.1f}  "
            f"ROI={r['roi_tier']} (conf={conf})"
        )
        print(f"   {m.explanation}")
    if report["rejected"]:
        print(f"\nRejected: {len(report['rejected'])}")
        for u, rej in report["rejected"]:
            print(f"  @{u}: {format_rejection(rej)}")
    print(f"\nSaved -> {out}")


def cmd_match_all(args) -> None:
    if not os.path.isdir(ENGINE1_OUTPUT):
        print(f"{ENGINE1_OUTPUT} not found")
        return

    brand_files = [f for f in os.listdir(ENGINE1_OUTPUT) if f.startswith("brand_") and f.endswith(".json")]
    if not brand_files:
        print(f"No brand files in {ENGINE1_OUTPUT}")
        return

    profiles, scores, funnels, sentiments, eng_confs = _load_influencers(args.engine2_dir)
    if not profiles:
        print("No influencer profiles available.")
        return

    for bf in brand_files:
        brand_slug = bf.replace("brand_", "").replace(".json", "")
        brand = from_json(BrandProfile, os.path.join(ENGINE1_OUTPUT, bf))
        report = match_brand(
            brand, profiles, scores,
            top_n=args.top, min_score=args.min_score,
            multi_country=args.multi_country, multi_tier=args.multi_tier,
            funnel_lookup=funnels, sentiment_lookup=sentiments,
            engagement_confidence_lookup=eng_confs,
            goal_override=args.goal,
            role="admin",
        )
        out = os.path.join(ENGINE4_OUTPUT, f"match_{brand_slug}_top{args.top}.json")
        _save_results(report, out)
        print(
            f"  {brand.brand_name}: {len(report['results'])} matched, "
            f"{len(report['rejected'])} rejected -> {out}  "
            f"(profile={report.get('weight_profile_used') or '-'})"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Engine 4: Brand -> Influencer Matching")
    subs = parser.add_subparsers(dest="command", required=True)

    p_one = subs.add_parser("match", help="Match a single brand")
    p_one.add_argument("--brand", required=True, help="Brand slug (e.g. 'eshop' for brand_eshop.json)")
    p_one.add_argument("--top", type=int, default=10)
    p_one.add_argument("--min-score", type=float, default=30.0)
    p_one.add_argument("--multi-country", action="store_true")
    p_one.add_argument("--multi-tier", action="store_true",
                       help="Bypass budget->tier compatibility (T2.8)")
    p_one.add_argument("--goal", default=None,
                       help="Override brand.campaign_goal (sales|awareness|engagement) for what-if analysis")
    p_one.add_argument("--engine2-dir", default=ENGINE2_OUTPUT, dest="engine2_dir",
                       help=f"Directory of Engine 2 outputs (default: {ENGINE2_OUTPUT})")
    p_one.set_defaults(func=cmd_match)

    p_all = subs.add_parser("match-all", help="Match every brand in engine 1/output")
    p_all.add_argument("--top", type=int, default=10)
    p_all.add_argument("--min-score", type=float, default=30.0)
    p_all.add_argument("--multi-country", action="store_true")
    p_all.add_argument("--multi-tier", action="store_true")
    p_all.add_argument("--goal", default=None)
    p_all.add_argument("--engine2-dir", default=ENGINE2_OUTPUT, dest="engine2_dir")
    p_all.set_defaults(func=cmd_match_all)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
