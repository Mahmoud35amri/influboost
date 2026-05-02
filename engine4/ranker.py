"""Engine 4 — Ranking via goal-aware weighted dimensions.

Each match returns 5 numbers + dimension breakdown:
  match_score    overall fit 0-100
  cultural_fit   reuses Engine 3's `cultural_relevance` (one source of truth)
  niche_fit      industry/category cosine
  risk_score     0-100 composite (lower = safer); see `_composite_risk`
  predicted_roi  directional only — clipped to 50 when engagement_confidence == "low"

Matching dimensions live in `engine4/weights.py`. When `campaign_goal` is
"sales" / "awareness" / "engagement", a goal-tuned `MatchWeightProfile` is
selected. When funnel signals are missing, their weight redistributes to
the remaining dims (mirrors Engine 3's `redistribute_when_no_sentiment`).
"""
import math
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import (
    BrandProfile,
    InfluencerProfile,
    InfluencerScore,
    InfluencerSentiment,
    FunnelReport,
)

from .vectors import build_brand_vector, build_influencer_vector, cosine
from .weights import (
    MatchWeightProfile,
    DIMENSION_KEYS,
    get_profile_for_goal,
    redistribute_when_no_funnel,
)


def per_dimension_cosines(brand: BrandProfile, influencer: InfluencerProfile) -> dict[str, float]:
    """Cosine similarity per *cosine* dimension, 0..1. (Score / funnel
    dimensions are already 0..1 normalised values, not cosines.)"""
    bv = build_brand_vector(brand)
    iv = build_influencer_vector(influencer)
    return {dim: cosine(bv[dim], iv[dim]) for dim in bv}


def _scalar_dimensions(
    score: InfluencerScore,
    funnel: FunnelReport | None,
) -> dict[str, float | None]:
    """Engine 3 score + Engine 2 funnel signals normalised to 0..1.

    A value of `None` means "no signal for this dim" — caller drops it from
    the weight profile and redistributes."""
    out: dict[str, float | None] = {
        "score_overall":     max(0.0, min(1.0, (score.overall_score or 0.0) / 100.0)),
        "score_conversion":  max(0.0, min(1.0, (score.conversion_score or 0.0) / 100.0)),
        "score_engagement":  max(0.0, min(1.0, (score.engagement_score or 0.0) / 100.0)),
        # sentiment_score is 0.0 when sentiment is unavailable (engine3 sets it
        # explicitly when sentiment_present=False). Treat 0.0 as missing, not
        # neutral — engine3's redistribute_when_no_sentiment already absorbed
        # the weight for the overall_score, so a 0.0 here is a genuine gap.
        "score_sentiment":   None if (score.sentiment_score or 0.0) <= 0 else max(0.0, min(1.0, score.sentiment_score / 100.0)),
    }
    if funnel is not None:
        out["funnel_buy_intent"] = max(0.0, min(1.0, funnel.buy_intent_score or 0.0))
        out["funnel_safety"]     = max(0.0, min(1.0, 1.0 - (funnel.complaint_ratio or 0.0)))
        out["funnel_tufo"]       = max(0.0, min(1.0, funnel.tufo_ratio or 0.0))
    else:
        out["funnel_buy_intent"] = None
        out["funnel_safety"]     = None
        out["funnel_tufo"]       = None
    return out


def _composite_risk(
    score: InfluencerScore,
    funnel: FunnelReport | None,
    sentiment: InfluencerSentiment | None,
) -> tuple[float, dict]:
    """Composite risk 0..100. Lower = safer.

    Components (each clipped to 0..100):
      - authenticity_inverse : `100 - authenticity_score`, weight 0.5 (always present)
      - complaint            : `complaint_ratio * 100`,   weight 0.3 (when funnel)
      - sentiment_volatility : `consistency * 100`,        weight 0.2 (when sentiment)

    When a component is absent, its weight redistributes pro-rata over the
    remaining present components (missing-at-random principle).
    """
    components: dict[str, dict] = {}

    auth_inv = max(0.0, min(100.0, 100.0 - (score.authenticity_score or 0.0)))
    components["authenticity_inverse"] = {"value": round(auth_inv, 2), "base_weight": 0.5}

    if funnel is not None:
        complaint = max(0.0, min(100.0, (funnel.complaint_ratio or 0.0) * 100.0))
        components["complaint"] = {"value": round(complaint, 2), "base_weight": 0.3}

    if sentiment is not None and (sentiment.sentiment_consistency or 0.0) > 0:
        # `sentiment_consistency` is std-dev style — higher std = more volatile.
        # Engine 2 already normalises it to ~[0, 1] band; clip defensively.
        vol = max(0.0, min(1.0, sentiment.sentiment_consistency or 0.0)) * 100.0
        components["sentiment_volatility"] = {"value": round(vol, 2), "base_weight": 0.2}

    total_w = sum(c["base_weight"] for c in components.values())
    if total_w <= 0:
        return 0.0, {"components": components, "effective_weights": {}}

    eff_w: dict[str, float] = {k: c["base_weight"] / total_w for k, c in components.items()}
    risk = sum(eff_w[k] * components[k]["value"] for k in components)

    # Tier penalty stays — macro/mega creators are higher-stakes for brands.
    if score.tier in ("macro", "mega"):
        risk = min(100.0, risk * 1.1)

    return round(risk, 2), {
        "components": {k: c["value"] for k, c in components.items()},
        "effective_weights": {k: round(v, 4) for k, v in eff_w.items()},
        "tier_penalty_applied": score.tier in ("macro", "mega"),
    }


def compute_match_score(
    brand: BrandProfile,
    influencer: InfluencerProfile,
    score: InfluencerScore,
    funnel: FunnelReport | None = None,
    sentiment: InfluencerSentiment | None = None,
    engagement_confidence: str = "unknown",
    weight_profile: MatchWeightProfile | None = None,
    goal_override: str | None = None,
) -> dict:
    """Compute one (brand, creator) match.

    `goal_override` lets the caller force a specific weight profile (CLI
    `--goal sales` for what-if analysis). Otherwise the profile is picked from
    `brand.campaign_goal`.
    """
    # ── Resolve weight profile (goal-aware, with funnel redistribution) ──
    if weight_profile is None:
        goal = (goal_override or brand.campaign_goal or "").strip().lower()
        weight_profile = get_profile_for_goal(goal)
    if funnel is None:
        weight_profile = redistribute_when_no_funnel(weight_profile)

    # ── Per-dimension values ──
    cosines = per_dimension_cosines(brand, influencer)        # {industry, country, audience_*}
    scalars = _scalar_dimensions(score, funnel)               # {score_*, funnel_*} (some None)

    dim_values: dict[str, float] = {}
    dim_values.update(cosines)
    for k, v in scalars.items():
        if v is not None:
            dim_values[k] = v

    # ── Drop-and-redistribute any score_* dim that came back None ──
    dropped_signals: list[str] = []
    for k in ("score_sentiment",):
        if scalars.get(k) is None and getattr(weight_profile, f"w_{k}", 0.0) > 0:
            dropped_signals.append(k)
    if dropped_signals:
        from .weights import redistribute_when_no_score
        weight_profile = redistribute_when_no_score(weight_profile, dropped_signals)
    if funnel is None:
        dropped_signals.extend(["funnel_buy_intent", "funnel_safety", "funnel_tufo"])

    # ── Weighted sum ──
    total_w = 0.0
    weighted = 0.0
    contributions: dict[str, float] = {}
    for dim, w in weight_profile.items():
        if w <= 0 or dim not in dim_values:
            contributions[dim] = 0.0
            continue
        contrib = w * dim_values[dim]
        weighted += contrib
        total_w += w
        contributions[dim] = round(contrib, 4)

    if total_w <= 0:
        match_raw = 0.0
    else:
        match_raw = weighted / total_w   # normalise so 1.0 == perfect across present dims

    # Tiny tie-breaker noise from raw engagement_rate.
    noise = min(0.01, max(0.0, (influencer.engagement_rate or 0.0) / 1000.0))
    match_score = max(0.0, min(100.0, (match_raw + noise) * 100))

    # ── Derived scores ──
    cultural_fit = round(max(0.0, min(100.0, score.cultural_relevance or 0.0)), 2)  # T1.5: reuse E3
    niche_fit = round(cosines.get("industry", 0.0) * 100, 2)

    risk_score, risk_breakdown = _composite_risk(score, funnel, sentiment)

    # ── Predicted ROI with confidence-aware clamping (T1.6) ──
    if (influencer.followers or 0) > 0 and (influencer.engagement_rate or 0) > 0:
        roi_raw = (
            influencer.engagement_rate
            * math.log10(influencer.followers + 1)
            * (match_score / 100.0)
        )
        predicted_roi = min(100.0, roi_raw * 8)
    else:
        predicted_roi = 0.0

    confidence_label = (engagement_confidence or "unknown").lower()
    if confidence_label == "low":
        predicted_roi = min(predicted_roi, 50.0)
        roi_confidence = "low"
    elif confidence_label == "medium":
        roi_confidence = "medium"
    elif confidence_label == "high":
        roi_confidence = "high"
    else:
        roi_confidence = "unknown"

    return {
        "match_score":   round(match_score, 2),
        "cultural_fit":  cultural_fit,
        "niche_fit":     niche_fit,
        "risk_score":    risk_score,
        "risk_components": risk_breakdown,
        "predicted_roi": round(predicted_roi, 2),
        "roi_confidence": roi_confidence,
        "dimensions":    {k: round(v, 3) for k, v in dim_values.items()},
        "cosines":       {k: round(v, 3) for k, v in cosines.items()},
        "contributions": contributions,
        "weight_profile_used": weight_profile.name,
        "dropped_signals": dropped_signals,
    }


def roi_tier(predicted_roi: float) -> str:
    """ROI is fake-precise. UI should show this tier instead of the raw number."""
    if predicted_roi >= 50:
        return "High"
    if predicted_roi >= 20:
        return "Medium"
    return "Low"
