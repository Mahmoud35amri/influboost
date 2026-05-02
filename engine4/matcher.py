"""Engine 4 — Main matching orchestrator.

`match_brand(brand, profiles, scores, ...)` returns a ranked list of dicts:
  - match: MatchResult dataclass
  - dimensions: per-dimension cosines/scalars (admin radar surface)
  - cosines: subset — just the demographic cosines (5-axis radar)
  - contributions: per-dim weighted contribution to the final score
  - risk_components: composite risk breakdown
  - roi_tier: "Low" | "Medium" | "High"
  - roi_confidence: "low" | "medium" | "high" | "unknown"
  - weight_profile_used: name of MatchWeightProfile applied
  - dropped_signals: dims dropped due to missing engine 2 data

Now consumes Engine 2 directly: `funnel_lookup` / `sentiment_lookup` /
`engagement_meta_lookup` are passed in by the caller (CLI / backend) so the
matcher itself is stateless.
"""
import sys, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import (
    BrandProfile,
    InfluencerProfile,
    InfluencerScore,
    InfluencerSentiment,
    FunnelReport,
    MatchResult,
)

from .filters import passes_hard_filters, load_admin_state
from .ranker import compute_match_score, roi_tier
from .explainer import explain


def match_brand(
    brand: BrandProfile,
    influencer_profiles: list[InfluencerProfile],
    influencer_scores: dict[str, InfluencerScore],
    *,
    top_n: int = 10,
    min_score: float = 30.0,
    multi_country: bool = False,
    multi_tier: bool = False,
    funnel_lookup: dict[str, FunnelReport] | None = None,
    sentiment_lookup: dict[str, InfluencerSentiment] | None = None,
    engagement_confidence_lookup: dict[str, str] | None = None,
    goal_override: str | None = None,
    role: str = "brand",
) -> dict:
    """Match all influencers against `brand`. Returns ranked top-N + rejection log.

    `influencer_scores` keyed by `username`. Profiles without a score are
    rejected with kind="no_score". `funnel_lookup` / `sentiment_lookup` /
    `engagement_confidence_lookup` are optional — when provided they let the
    ranker apply funnel-aware weights, composite risk, and ROI confidence
    clipping. When absent, the ranker falls back gracefully (Engine 4 still
    works on Engine 1 data alone, with reduced fidelity).

    `role` is forwarded to the explainer so admin-only rationale (specific
    complaint quotes, raw risk percentages) can be unlocked.
    """
    admin_state = load_admin_state()
    funnel_lookup = funnel_lookup or {}
    sentiment_lookup = sentiment_lookup or {}
    engagement_confidence_lookup = engagement_confidence_lookup or {}

    candidates: list[dict] = []
    rejected_log: list[tuple[str, dict]] = []

    for profile in influencer_profiles:
        score = influencer_scores.get(profile.username)
        if score is None:
            rejected_log.append((profile.username, {
                "kind": "no_score",
                "message": "Engine 3 has not scored this creator yet.",
            }))
            continue

        passes, rejection = passes_hard_filters(
            profile, score, brand,
            min_score=min_score,
            multi_country=multi_country,
            multi_tier=multi_tier,
            admin_state=admin_state,
            goal_override=goal_override,
        )
        if not passes:
            rejected_log.append((profile.username, rejection))
            continue

        funnel = funnel_lookup.get(profile.username)
        sentiment = sentiment_lookup.get(profile.username)
        eng_conf = engagement_confidence_lookup.get(profile.username, "unknown")

        breakdown = compute_match_score(
            brand, profile, score,
            funnel=funnel,
            sentiment=sentiment,
            engagement_confidence=eng_conf,
            goal_override=goal_override,
        )
        explanation = explain(
            brand, profile, breakdown, score,
            funnel=funnel, role=role,
            goal_override=goal_override,
        )

        match = MatchResult(
            brand_name=brand.brand_name,
            influencer_username=profile.username,
            platform=profile.platform,
            match_score=breakdown["match_score"],
            predicted_roi=breakdown["predicted_roi"],
            cultural_fit=breakdown["cultural_fit"],
            risk_score=breakdown["risk_score"],
            niche_fit=breakdown["niche_fit"],
            explanation=explanation,
            roi_confidence=breakdown["roi_confidence"],
        )
        candidates.append({
            "match": match,
            "dimensions": breakdown["dimensions"],
            "cosines": breakdown["cosines"],
            "contributions": breakdown["contributions"],
            "risk_components": breakdown["risk_components"],
            "roi_tier": roi_tier(breakdown["predicted_roi"]),
            "roi_confidence": breakdown["roi_confidence"],
            "weight_profile_used": breakdown["weight_profile_used"],
            "dropped_signals": breakdown["dropped_signals"],
        })

    # Sort by match_score desc, then predicted_roi as tie-breaker.
    candidates.sort(
        key=lambda c: (c["match"].match_score, c["match"].predicted_roi),
        reverse=True,
    )

    candidates = _diversify(candidates)

    return {
        "results": candidates[:top_n],
        "total_evaluated": len(influencer_profiles),
        "total_passed_filters": len(candidates),
        "rejected": rejected_log,
        "weight_profile_used": (
            candidates[0]["weight_profile_used"] if candidates
            else None
        ),
    }


def _diversify(candidates: list[dict]) -> list[dict]:
    """If the top 3 share niche + country, demote one to bring variety.
    Hackathon-honest: with our small dataset this is mostly a no-op. The
    hook is here so the UI logic doesn't change when we scale data later.
    """
    if len(candidates) < 4:
        return candidates

    top3 = candidates[:3]
    sigs = [
        (c["dimensions"].get("industry", 0), c["dimensions"].get("country", 0))
        for c in top3
    ]
    if len(set(sigs)) == 1:
        for i in range(3, len(candidates)):
            sig_i = (
                candidates[i]["dimensions"].get("industry", 0),
                candidates[i]["dimensions"].get("country", 0),
            )
            if sig_i != sigs[0]:
                candidates[2], candidates[i] = candidates[i], candidates[2]
                break

    return candidates
