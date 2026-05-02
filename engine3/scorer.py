"""Engine 3 — Main scorer orchestrator.

Single entry point: `score_one(profile, sentiment=None, auth=None, ...)`.
Returns a dict with:
  - InfluencerScore dataclass (numeric, for Engine 4)
  - verdicts dict (per-component plain-language for the hub UI)
  - weakest_component (str, drives "what to improve" tips)
  - weight_profile_used (str, for transparency in the admin panel)
  - conversion_provenance (dict, sub-signal breakdown for the admin panel)
"""
import sys, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import (
    InfluencerProfile,
    InfluencerScore,
    InfluencerSentiment,
    AuthenticityReport,
    FunnelReport,
)

from .components import (
    classify_tier,
    engagement_score,
    authenticity_score,
    cultural_relevance_score,
    consistency_score,
    sentiment_score,
    conversion_score,
)
from .weights import get_profile, redistribute_when_no_sentiment
from .verdicts import to_verdict, weakest_component


# Components with `w_growth==0` everywhere — kept out of the output dict and
# verdict map so the dashboard doesn't have to filter dead axes. See
# `engine3/weights.py` module docstring for why growth is parked at zero.
_DROPPED_COMPONENTS = {"growth"}


def score_one(
    profile: InfluencerProfile,
    sentiment: InfluencerSentiment | None = None,
    auth: AuthenticityReport | None = None,
    funnel: FunnelReport | None = None,
    weight_profile_name: str = "tunisia_default",
    target_country: str = "",
) -> dict:
    """Score a single influencer.

    Args:
        profile: from Engine 1
        sentiment: from Engine 2 (optional — gracefully degrades when None)
        auth: from Engine 2 authenticity (optional)
        funnel: from Engine 2 funnel intent (optional). When present, supplies
            `buy_intent_score` for conversion and `complaint_ratio` for
            brand-risk discounting.
        weight_profile_name: which CulturalWeightProfile to use
        target_country: override profile.country for cultural relevance scoring

    Returns dict — see module docstring.
    """
    weights = get_profile(weight_profile_name)
    used_country = target_country or profile.country

    # ── Compute components ──
    eng_value, eng_meta = engagement_score(profile)
    conv_value, conv_provenance = conversion_score(profile, sentiment, funnel)

    components: dict[str, float | None] = {
        "engagement":         eng_value,
        "authenticity":       authenticity_score(profile, auth),
        "cultural_relevance": cultural_relevance_score(profile, used_country, sentiment),
        "consistency":        consistency_score(profile),
        "sentiment":          sentiment_score(sentiment),  # may be None
        "conversion":         conv_value,
    }

    # ── Redistribute weight when sentiment missing ──
    sentiment_present = components["sentiment"] is not None
    if not sentiment_present:
        weights = redistribute_when_no_sentiment(weights)

    # ── Weighted overall — w_growth is 0 in every profile so growth is dropped. ──
    overall = (
        weights.w_engagement * components["engagement"]
        + weights.w_authenticity * components["authenticity"]
        + weights.w_cultural * components["cultural_relevance"]
        + weights.w_consistency * components["consistency"]
        + weights.w_conversion * components["conversion"]
    )
    if sentiment_present:
        overall += weights.w_sentiment * components["sentiment"]

    components["overall"] = round(overall, 2)

    # ── Build dataclass output ──
    score = InfluencerScore(
        username=profile.username,
        platform=profile.platform,
        overall_score=round(overall, 2),
        engagement_score=round(components["engagement"], 2),
        authenticity_score=round(components["authenticity"], 2),
        sentiment_score=round(components["sentiment"], 2) if sentiment_present else 0.0,
        growth_score=0.0,
        cultural_relevance=round(components["cultural_relevance"], 2),
        consistency_score=round(components["consistency"], 2),
        conversion_score=round(components["conversion"], 2),
        tier=classify_tier(profile.followers),
    )

    # ── Verdicts (skip dropped axes; weakest_component only sees active axes) ──
    verdicts = {
        k: to_verdict(k, v)
        for k, v in components.items()
        if k not in _DROPPED_COMPONENTS
    }
    weakest_input = {
        k: v for k, v in components.items() if k not in _DROPPED_COMPONENTS
    }

    # ── Funnel-derived audience examples for verdict drilldowns ──
    audience_examples: dict = {}
    if funnel is not None:
        audience_examples = {
            "bufo":      list(funnel.top_bufo_examples or [])[:3],
            "mufo":      list(funnel.top_mufo_examples or [])[:3],
            "complaint": list(funnel.top_complaint_examples or [])[:3],
            "lexicon_version": funnel.lexicon_version,
        }

    return {
        "score": score,
        "verdicts": verdicts,
        "weakest_component": weakest_component(weakest_input),
        "weight_profile_used": weights.name,
        "sentiment_available": sentiment_present,
        "funnel_available": funnel is not None,
        "engagement_confidence": eng_meta.get("confidence", "unknown"),
        "engagement_meta": eng_meta,
        "conversion_provenance": conv_provenance,
        "audience_examples": audience_examples,
    }
