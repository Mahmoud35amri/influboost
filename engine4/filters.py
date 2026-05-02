"""Engine 4 — Hard filters (deal-breakers).

Returns structured rejection records: each rejection is a dict with `kind`,
optional `value`, and a human-readable `message` so the frontend can render
a clean "why this creator was excluded" line.

Per the hub.md spec, the admin can hide low-quality influencers via
`engine 1/output/admin_state.json`:

    {"some_username": {"hidden": true}, ...}

Engine 4 reads this file once per match call and excludes any flagged users
from brand-facing match results. Brands never see the moderation layer.

Tier-2 additions (2026-05-02 plan):
- T2.7 competitor exclusion via `BrandProfile.excluded_handles` overlap with
  `InfluencerProfile.brand_collaborations`.
- T2.8 budget-tier compatibility (`budget_range` → allowed creator tiers,
  with `multi_tier=True` override for big brands experimenting cross-tier).
- T2.9 goal-aware quality gates (sales requires `conversion_score >= 50`,
  engagement requires `engagement_score >= 50`, awareness drops both).
- T2.10 goal-aware audience-country share thresholds (awareness 0.15,
  engagement 0.25, sales 0.40).
- T2.11 structured rejection records (kind/value/message).
"""
import json
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import BrandProfile, InfluencerProfile, InfluencerScore


ADMIN_STATE_FILE = "engine 1/output/admin_state.json"


def load_admin_state(path: str = ADMIN_STATE_FILE) -> dict:
    """Return the admin-state mapping. Empty dict if file is missing or invalid."""
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


# ─────────────────────────────────────────────────────────────────────
# Goal-aware thresholds
# ─────────────────────────────────────────────────────────────────────

# Audience-country share fallback when creator.country mismatches brand.target_country.
# Awareness brands accept much smaller diaspora signals than sales brands.
GOAL_COUNTRY_THRESHOLD = {
    "awareness":  0.15,
    "engagement": 0.25,
    "sales":      0.40,
    "":           0.30,   # default fallback
}

# Per-goal extra quality gates on top of `min_score` (which still gates overall).
GOAL_SCORE_GATES = {
    "sales":      {"conversion_score": 50.0},
    "engagement": {"engagement_score": 50.0},
    "awareness":  {},   # no extra gate — reach is the brief
    "":           {},
}

# T2.8 budget → allowed tiers. multi_tier=True bypasses this.
BUDGET_ALLOWED_TIERS = {
    "low":    {"nano", "micro"},
    "medium": {"micro", "mid"},
    "high":   {"mid", "macro", "mega"},
    "":       {"nano", "micro", "mid", "macro", "mega"},   # unspecified — allow all
}


# ─────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────

def _normalise_handle(h: str) -> str:
    return (h or "").strip().lower().lstrip("@")


def _excluded_handles_for(brand: BrandProfile) -> set[str]:
    """Brands can list competitors via `brand.excluded_handles` (T2.7).

    Field is optional — falls back to empty set when absent. Stored normalised
    so downstream comparisons can lower+strip-@ without re-parsing.
    """
    raw = getattr(brand, "excluded_handles", None) or []
    return {_normalise_handle(h) for h in raw if _normalise_handle(h)}


def _reject(kind: str, message: str, **extra) -> dict:
    out = {"kind": kind, "message": message}
    out.update(extra)
    return out


# ─────────────────────────────────────────────────────────────────────
# Main filter entry point
# ─────────────────────────────────────────────────────────────────────

def passes_hard_filters(
    influencer: InfluencerProfile,
    score: InfluencerScore,
    brand: BrandProfile,
    min_score: float = 30.0,
    multi_country: bool = False,
    multi_tier: bool = False,
    admin_state: dict | None = None,
    goal_override: str | None = None,
) -> tuple[bool, dict]:
    """Returns (passes, rejection_record).

    `rejection_record` is `{}` when passes; otherwise a dict with `kind` +
    `message` + structured value (so the frontend can render clean copy).
    """
    state = admin_state if admin_state is not None else load_admin_state()
    user_state = state.get(influencer.username, {}) if isinstance(state, dict) else {}
    if isinstance(user_state, dict) and user_state.get("hidden"):
        return False, _reject("hidden_by_admin",
                              "Hidden by admin moderation.")

    goal = (goal_override or brand.campaign_goal or "").strip().lower()

    # T2.7 — competitor exclusion (cheap reject, runs early)
    excluded = _excluded_handles_for(brand)
    if excluded:
        creator_collabs = {
            _normalise_handle(h)
            for h in (influencer.brand_collaborations or [])
            if _normalise_handle(h)
        }
        overlap = excluded & creator_collabs
        if overlap:
            return False, _reject(
                "competitor_collab",
                f"Has prior collab with excluded brand: {sorted(overlap)[0]}.",
                value=sorted(overlap),
            )

    # T2.8 — budget × tier compatibility
    if not multi_tier:
        budget = (brand.budget_range or "").strip().lower()
        allowed = BUDGET_ALLOWED_TIERS.get(budget, BUDGET_ALLOWED_TIERS[""])
        if score.tier and score.tier not in allowed:
            return False, _reject(
                "budget_tier_mismatch",
                f"{score.tier} creator outside the {budget or 'unspecified'} budget band.",
                value={"creator_tier": score.tier, "allowed": sorted(allowed), "budget": budget},
            )

    # Existing — overall_score gate
    if (score.overall_score or 0) < min_score:
        return False, _reject(
            "below_min_score",
            f"Overall score {score.overall_score:.1f} is below the {min_score:.0f} cut-off.",
            value=min_score,
        )

    # T2.9 — goal-aware quality gates
    extra_gates = GOAL_SCORE_GATES.get(goal, {})
    for field_name, threshold in extra_gates.items():
        actual = getattr(score, field_name, 0.0) or 0.0
        if actual < threshold:
            pretty = field_name.replace("_score", "").replace("_", " ")
            return False, _reject(
                f"below_{field_name}_gate",
                f"{goal.title()} brief requires {pretty} ≥ {threshold:.0f}; got {actual:.1f}.",
                value={"field": field_name, "threshold": threshold, "actual": round(actual, 2)},
            )

    # T2.10 — country gate with goal-aware audience-share fallback
    if not multi_country and brand.target_country and influencer.country:
        if brand.target_country != influencer.country:
            audience_share = (influencer.audience_top_countries or {}).get(brand.target_country, 0.0)
            threshold = GOAL_COUNTRY_THRESHOLD.get(goal, GOAL_COUNTRY_THRESHOLD[""])
            if audience_share < threshold:
                return False, _reject(
                    "country_mismatch",
                    f"Country mismatch — {audience_share*100:.0f}% of audience in {brand.target_country}, "
                    f"{goal or 'default'} brief requires ≥ {threshold*100:.0f}%.",
                    value={
                        "creator_country": influencer.country,
                        "brand_target": brand.target_country,
                        "audience_share": round(audience_share, 4),
                        "threshold": threshold,
                    },
                )

    return True, {}
