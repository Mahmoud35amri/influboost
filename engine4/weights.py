"""Engine 4 — Match weight profiles, keyed by `BrandProfile.campaign_goal`.

Mirrors `engine3/weights.py:CulturalWeightProfile` shape: each profile sums
to ~1.0 across its named dimensions, and `redistribute_when_no_funnel`
re-normalises pro-rata when Engine 2 funnel signals are missing.

Three goal presets:
- `sales_default`     — heavy on conversion + buy-intent + industry alignment.
- `awareness_default` — heavy on reach (cultural country) + TUFO funnel; lighter
                        on conversion (the brand isn't trying to close, yet).
- `engagement_default`— heavy on engagement_score + sentiment + cultural fit.

Dimensions present (all weights sum to 1.0 inside a profile):
- `industry`           : cosine on niche × brand industry
- `country`            : cosine on creator country × brand target country
- `audience_age`       : cosine on age distribution
- `audience_gender`    : cosine on gender distribution
- `audience_country`   : cosine on audience country distribution
- `score_overall`      : `score.overall_score / 100`     — generic quality lift
- `score_conversion`   : `score.conversion_score / 100`  — what brands pay for
- `score_engagement`   : `score.engagement_score / 100`
- `score_sentiment`    : `score.sentiment_score / 100`
- `funnel_buy_intent`  : `funnel.buy_intent_score`       — only when funnel available
- `funnel_safety`      : `1 - funnel.complaint_ratio`    — only when funnel available
- `funnel_tufo`        : `funnel.tufo_ratio`             — top-of-funnel awareness signal

When `funnel_*` weights drop (no engine 2 funnel data), they pro-rata
redistribute over the remaining dims via `redistribute_when_no_funnel`.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict


# Canonical dimension order — matches `MatchWeightProfile` field names.
# Used by ranker.py to iterate weights.
DIMENSION_KEYS: tuple[str, ...] = (
    "industry",
    "country",
    "audience_age",
    "audience_gender",
    "audience_country",
    "score_overall",
    "score_conversion",
    "score_engagement",
    "score_sentiment",
    "funnel_buy_intent",
    "funnel_safety",
    "funnel_tufo",
)


@dataclass
class MatchWeightProfile:
    """Per-goal dimension weights for Engine 4's match score.

    Sum of all `w_*` fields should be ~1.0 in any well-formed instance.
    """
    name: str
    goal: str = ""                          # "sales" | "awareness" | "engagement" | ""
    # Hard cosines on demographics + niche
    w_industry: float = 0.0
    w_country: float = 0.0
    w_audience_age: float = 0.0
    w_audience_gender: float = 0.0
    w_audience_country: float = 0.0
    # Engine 3 score lifts
    w_score_overall: float = 0.0
    w_score_conversion: float = 0.0
    w_score_engagement: float = 0.0
    w_score_sentiment: float = 0.0
    # Engine 2 funnel signals (zeroed when funnel unavailable)
    w_funnel_buy_intent: float = 0.0
    w_funnel_safety: float = 0.0
    w_funnel_tufo: float = 0.0

    def as_dict(self) -> dict:
        return asdict(self)

    def items(self) -> list[tuple[str, float]]:
        """(dimension_key, weight) pairs in canonical order."""
        return [(k, getattr(self, f"w_{k}")) for k in DIMENSION_KEYS]

    def total(self) -> float:
        return sum(w for _, w in self.items())


# ─────────────────────────────────────────────────────────────────────
# Presets
# ─────────────────────────────────────────────────────────────────────

DEFAULT_PROFILES: dict[str, MatchWeightProfile] = {
    # Sales-driven brand: the influencer must move product. Conversion
    # score, buy-intent funnel signal, and industry alignment dominate.
    # Demographics matter less than the proven-buyer audience.
    "sales_default": MatchWeightProfile(
        name="sales_default",
        goal="sales",
        w_industry=0.18,
        w_country=0.08,
        w_audience_age=0.05,
        w_audience_gender=0.04,
        w_audience_country=0.10,
        w_score_overall=0.05,
        w_score_conversion=0.20,
        w_score_engagement=0.05,
        w_score_sentiment=0.03,
        w_funnel_buy_intent=0.15,
        w_funnel_safety=0.07,
        w_funnel_tufo=0.0,
    ),
    # Awareness brand (top-of-funnel): reach + cultural country fit + TUFO
    # signal carry the match. Conversion is a tiebreaker, not a gate.
    "awareness_default": MatchWeightProfile(
        name="awareness_default",
        goal="awareness",
        w_industry=0.10,
        w_country=0.15,
        w_audience_age=0.08,
        w_audience_gender=0.05,
        w_audience_country=0.20,
        w_score_overall=0.10,
        w_score_conversion=0.04,
        w_score_engagement=0.10,
        w_score_sentiment=0.05,
        w_funnel_buy_intent=0.0,
        w_funnel_safety=0.05,
        w_funnel_tufo=0.08,
    ),
    # Engagement brand: comments, replies, sentiment vibe. Cultural balanced;
    # demographics matter for audience-resonance prediction.
    "engagement_default": MatchWeightProfile(
        name="engagement_default",
        goal="engagement",
        w_industry=0.12,
        w_country=0.10,
        w_audience_age=0.08,
        w_audience_gender=0.06,
        w_audience_country=0.12,
        w_score_overall=0.08,
        w_score_conversion=0.05,
        w_score_engagement=0.18,
        w_score_sentiment=0.10,
        w_funnel_buy_intent=0.04,
        w_funnel_safety=0.05,
        w_funnel_tufo=0.02,
    ),
    # Generic fallback — used when brand.campaign_goal is empty/unknown.
    # Roughly the legacy `DIMENSION_WEIGHTS` shape from the pre-T1 ranker,
    # plus a small slot for funnel signals so Engine 2 isn't entirely wasted.
    "default": MatchWeightProfile(
        name="default",
        goal="",
        w_industry=0.20,
        w_country=0.12,
        w_audience_age=0.10,
        w_audience_gender=0.08,
        w_audience_country=0.15,
        w_score_overall=0.10,
        w_score_conversion=0.10,
        w_score_engagement=0.05,
        w_score_sentiment=0.03,
        w_funnel_buy_intent=0.04,
        w_funnel_safety=0.03,
        w_funnel_tufo=0.0,
    ),
}


_GOAL_TO_PROFILE: dict[str, str] = {
    "sales": "sales_default",
    "awareness": "awareness_default",
    "engagement": "engagement_default",
}


def get_profile_for_goal(goal: str | None) -> MatchWeightProfile:
    """Look up the preset matched to `campaign_goal`. Falls back to `default`."""
    key = _GOAL_TO_PROFILE.get((goal or "").strip().lower())
    if key is None:
        return DEFAULT_PROFILES["default"]
    return DEFAULT_PROFILES[key]


def get_profile(name: str) -> MatchWeightProfile:
    return DEFAULT_PROFILES.get(name, DEFAULT_PROFILES["default"])


def list_profiles() -> list[str]:
    return list(DEFAULT_PROFILES.keys())


# ─────────────────────────────────────────────────────────────────────
# Redistribution helpers — mirror engine3/weights.redistribute_when_no_*
# ─────────────────────────────────────────────────────────────────────

def _rebuild(profile: MatchWeightProfile, name_suffix: str, **overrides) -> MatchWeightProfile:
    base = dict(
        name=profile.name + name_suffix,
        goal=profile.goal,
        **{f"w_{k}": getattr(profile, f"w_{k}") for k in DIMENSION_KEYS},
    )
    base.update(overrides)
    return MatchWeightProfile(**base)


def _pro_rata(profile: MatchWeightProfile, name_suffix: str, drop_keys: list[str]) -> MatchWeightProfile:
    """Drop the named dims, redistribute their combined weight pro-rata over
    the rest. Returns a new profile."""
    drop_total = sum(getattr(profile, f"w_{k}") for k in drop_keys)
    if drop_total <= 0:
        return profile

    others_total = profile.total() - drop_total
    if others_total <= 0:
        # Nothing to redistribute into; return a profile with the dims zeroed.
        zeroed = {f"w_{k}": 0.0 for k in drop_keys}
        return _rebuild(profile, name_suffix, **zeroed)

    factor = 1.0 + (drop_total / others_total)
    overrides: dict[str, float] = {}
    for k in DIMENSION_KEYS:
        cur = getattr(profile, f"w_{k}")
        if k in drop_keys:
            overrides[f"w_{k}"] = 0.0
        else:
            overrides[f"w_{k}"] = round(cur * factor, 4)
    return _rebuild(profile, name_suffix, **overrides)


def redistribute_when_no_funnel(profile: MatchWeightProfile) -> MatchWeightProfile:
    """Engine 2 funnel may be missing — drop all `funnel_*` dims and re-spread
    their weight across the remaining ones."""
    return _pro_rata(profile, "_no_funnel",
                     ["funnel_buy_intent", "funnel_safety", "funnel_tufo"])


def redistribute_when_no_score(profile: MatchWeightProfile, missing: list[str]) -> MatchWeightProfile:
    """Drop named score_* dims when the underlying engine 3 component is
    unavailable (e.g. score_sentiment when sentiment never ran). Mirrors the
    funnel helper but caller-driven so we can pass any subset."""
    drop_keys = [k for k in missing if k.startswith("score_")]
    if not drop_keys:
        return profile
    return _pro_rata(profile, "_no_" + "_".join(d.replace("score_", "") for d in drop_keys), drop_keys)
