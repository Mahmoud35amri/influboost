"""Engine 3 — Cultural Weight Profiles.

Different weight configs for different markets/seasons. The pitch hook:
plug in any seasonal weight profile, scores rebalance.

Default profile gives w_cultural=0.20 (vs models.py's 0.10) — the NA cultural
intelligence layer is the moat, so it gets weight here.

Conversion (`w_conversion`) ties cultural as the highest single weight in
the v2 rebalance — the "what brands pay for" axis.

`w_growth` is intentionally **0** in every profile. Engine 1's
`infer_growth_rate_proxy` returns 0.0 whenever there are <6 dated posts or
the variance is too high, which is essentially every account in our current
dataset. Rather than emit a misleading neutral 50, growth is dropped from
the weighted average until real data arrives (Social Blade integration is
a v2 path). The `growth_score` component still computes and is reported in
the output JSON for transparency — it just contributes zero to overall.
"""
import sys, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import CulturalWeightProfile


DEFAULT_PROFILES: dict[str, CulturalWeightProfile] = {
    # Tunisia — default. Cultural relevance overweighted vs the base model;
    # conversion ties cultural at 0.2162 (the "what brands pay for" axis).
    # w_growth is intentionally zero — see module docstring.
    "tunisia_default": CulturalWeightProfile(
        name="tunisia_default",
        country="TN",
        season="default",
        w_engagement=0.1784,
        w_sentiment=0.1216,
        w_growth=0.0,
        w_authenticity=0.1459,
        w_cultural=0.2162,
        w_consistency=0.1216,
        w_conversion=0.2162,
    ),
    # Tunisia during Ramadan — sentiment + cultural matter more.
    # Audiences are less tolerant of off-tone content; engagement timing shifts.
    "tunisia_ramadan": CulturalWeightProfile(
        name="tunisia_ramadan",
        country="TN",
        season="ramadan",
        w_engagement=0.1423,
        w_sentiment=0.1739,
        w_growth=0.0,
        w_authenticity=0.1423,
        w_cultural=0.2339,
        w_consistency=0.0948,
        w_conversion=0.2127,
    ),
    # Morocco — same shape as TN default, but the country tag matters for
    # downstream Engine 4 filtering.
    "morocco_default": CulturalWeightProfile(
        name="morocco_default",
        country="MA",
        season="default",
        w_engagement=0.1784,
        w_sentiment=0.1216,
        w_growth=0.0,
        w_authenticity=0.1459,
        w_cultural=0.2162,
        w_consistency=0.1216,
        w_conversion=0.2162,
    ),
    # Generic NA / fallback when target country is unknown. Cultural weight
    # drops a bit since it can't cleanly match.
    "all_default": CulturalWeightProfile(
        name="all_default",
        country="ALL",
        season="default",
        w_engagement=0.2201,
        w_sentiment=0.1762,
        w_growth=0.0,
        w_authenticity=0.1322,
        w_cultural=0.1132,
        w_consistency=0.1322,
        w_conversion=0.2261,
    ),
}


def get_profile(name: str = "tunisia_default") -> CulturalWeightProfile:
    """Look up a profile by name. Falls back to tunisia_default."""
    return DEFAULT_PROFILES.get(name, DEFAULT_PROFILES["tunisia_default"])


def list_profiles() -> list[str]:
    return list(DEFAULT_PROFILES.keys())


def _rebuild(profile: CulturalWeightProfile, name_suffix: str, **overrides) -> CulturalWeightProfile:
    base = dict(
        name=profile.name + name_suffix,
        country=profile.country,
        season=profile.season,
        w_engagement=profile.w_engagement,
        w_sentiment=profile.w_sentiment,
        w_growth=profile.w_growth,
        w_authenticity=profile.w_authenticity,
        w_cultural=profile.w_cultural,
        w_consistency=profile.w_consistency,
        w_conversion=profile.w_conversion,
    )
    base.update(overrides)
    return CulturalWeightProfile(**base)


def redistribute_when_no_sentiment(profile: CulturalWeightProfile) -> CulturalWeightProfile:
    """Engine 2 might not be ready — when sentiment is unavailable, redistribute
    its weight pro-rata across the other components so totals still sum to ~1.0.

    Returns a NEW profile with the suffix `_no_sentiment`."""
    if profile.w_sentiment <= 0:
        return profile

    sentiment_w = profile.w_sentiment
    others_total = (
        profile.w_engagement
        + profile.w_growth
        + profile.w_authenticity
        + profile.w_cultural
        + profile.w_consistency
        + profile.w_conversion
    )
    if others_total <= 0:
        return profile

    factor = 1.0 + (sentiment_w / others_total)
    return _rebuild(
        profile,
        name_suffix="_no_sentiment",
        w_engagement=round(profile.w_engagement * factor, 4),
        w_sentiment=0.0,
        w_growth=round(profile.w_growth * factor, 4),
        w_authenticity=round(profile.w_authenticity * factor, 4),
        w_cultural=round(profile.w_cultural * factor, 4),
        w_consistency=round(profile.w_consistency * factor, 4),
        w_conversion=round(profile.w_conversion * factor, 4),
    )


def redistribute_when_no_conversion(profile: CulturalWeightProfile) -> CulturalWeightProfile:
    """Symmetric helper: when conversion can't be computed (e.g. zero posts/comments
    in the influencer feed), redistribute its weight pro-rata across the other
    components.

    In v0 this rarely fires — `conversion_score` returns a numeric blend even on
    sparse data via sub-signal redistribution. Kept for symmetry and v2-readiness.
    """
    if profile.w_conversion <= 0:
        return profile

    conv_w = profile.w_conversion
    others_total = (
        profile.w_engagement
        + profile.w_sentiment
        + profile.w_growth
        + profile.w_authenticity
        + profile.w_cultural
        + profile.w_consistency
    )
    if others_total <= 0:
        return profile

    factor = 1.0 + (conv_w / others_total)
    return _rebuild(
        profile,
        name_suffix="_no_conversion",
        w_engagement=round(profile.w_engagement * factor, 4),
        w_sentiment=round(profile.w_sentiment * factor, 4),
        w_growth=round(profile.w_growth * factor, 4),
        w_authenticity=round(profile.w_authenticity * factor, 4),
        w_cultural=round(profile.w_cultural * factor, 4),
        w_consistency=round(profile.w_consistency * factor, 4),
        w_conversion=0.0,
    )
