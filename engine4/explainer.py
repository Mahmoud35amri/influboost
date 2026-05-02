"""Engine 4 — Rule-based explanation templates.

Generates 1-2 sentence human-readable explanations for each match. Designed
to vary phrasing across:
  - match-score band (Excellent/Strong/Moderate/Weak/Poor)
  - campaign goal     (sales/awareness/engagement/default)
  - the strongest dimension (niche, cultural, funnel buy-intent, ...)

Tier-3 plan additions:
- T3.12 goal-aware lead via `LEAD_TEMPLATES[goal][strength]`.
- T3.13 funnel-quote pull-through (admin sees full quote; brand-facing copy
  is paraphrased so creators aren't named publicly inside complaints).
- T3.14 specific risk warnings — use `risk_components` to call out the
  failing component instead of a generic line.
- T3.15 rejection-explanation map (`format_rejection`).
"""
import sys, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import BrandProfile, InfluencerProfile, InfluencerScore, FunnelReport


# ─────────────────────────────────────────────────────────────────────
# Strength band + lead phrases per goal
# ─────────────────────────────────────────────────────────────────────

LEAD_TEMPLATES: dict[str, dict[str, str]] = {
    "sales": {
        "excellent": "Excellent sales fit",
        "strong":    "Strong sales fit",
        "moderate":  "Moderate sales fit",
        "weak":      "Weak sales fit",
        "poor":      "Poor sales fit",
    },
    "awareness": {
        "excellent": "Excellent awareness fit",
        "strong":    "Strong awareness fit",
        "moderate":  "Moderate awareness fit",
        "weak":      "Weak awareness fit",
        "poor":      "Poor awareness fit",
    },
    "engagement": {
        "excellent": "Excellent engagement fit",
        "strong":    "Strong engagement fit",
        "moderate":  "Moderate engagement fit",
        "weak":      "Weak engagement fit",
        "poor":      "Poor engagement fit",
    },
    "": {
        "excellent": "Excellent fit",
        "strong":    "Strong fit",
        "moderate":  "Moderate fit",
        "weak":      "Weak fit",
        "poor":      "Poor fit",
    },
}


_TIER_PHRASES = {
    "nano":  "nano-creator",
    "micro": "micro-influencer",
    "mid":   "mid-tier creator",
    "macro": "macro-influencer",
    "mega":  "celebrity-tier creator",
}

_COUNTRY_PHRASES = {
    "TN": "Tunisian",
    "MA": "Moroccan",
    "DZ": "Algerian",
    "LY": "Libyan",
    "EG": "Egyptian",
}


_RISK_COMPONENT_LABELS = {
    "authenticity_inverse": "authenticity",
    "complaint":            "audience complaint signal",
    "sentiment_volatility": "sentiment volatility",
}


def _strength_band(score: float) -> str:
    if score >= 80: return "excellent"
    if score >= 65: return "strong"
    if score >= 50: return "moderate"
    if score >= 35: return "weak"
    return "poor"


def _engagement_phrase(rate: float, tier: str) -> str:
    bands = {
        "nano":  (2.0, 7.0),
        "micro": (1.5, 4.0),
        "mid":   (1.0, 2.5),
        "macro": (0.5, 1.8),
        "mega":  (0.2, 1.2),
    }
    suspect, healthy = bands.get(tier, (1.0, 3.0))
    if rate >= healthy:
        return f"healthy engagement ({rate}%)"
    if rate >= suspect:
        return f"moderate engagement ({rate}%)"
    return f"low engagement for tier ({rate}%)"


def _strongest_dim(breakdown: dict) -> tuple[str, float]:
    """Return the (dim, contribution) with the largest weighted contribution.

    Used to pick which signal to call out in the explanation lead.
    """
    contribs = breakdown.get("contributions", {}) or {}
    if not contribs:
        return ("", 0.0)
    return max(contribs.items(), key=lambda kv: kv[1])


def _risk_warning(breakdown: dict, role: str) -> str:
    """Specific failing-component callout (T3.14). Brand-facing version is
    softened; admin sees the raw percentages.
    """
    risk = breakdown.get("risk_score", 0.0)
    if risk <= 25:
        return "clean authenticity signals"
    if risk < 60:
        return ""

    components = (breakdown.get("risk_components") or {}).get("components") or {}
    if not components:
        return "elevated authenticity risk"

    worst = max(components.items(), key=lambda kv: kv[1])
    name, value = worst
    label = _RISK_COMPONENT_LABELS.get(name, name)

    if role == "admin":
        if name == "authenticity_inverse":
            return f"{value:.0f}% inverse-authenticity flag"
        if name == "complaint":
            return f"{value:.0f}% audience complaint rate"
        if name == "sentiment_volatility":
            return f"{value:.0f}% sentiment volatility"
        return f"{label} elevated ({value:.0f})"

    # Brand-facing: drop raw percentage, keep the named axis.
    return f"elevated {label}"


def _funnel_quote(funnel: FunnelReport | None, kind: str) -> str:
    """Pull a single representative comment for `kind` ∈ {'bufo', 'complaint'}."""
    if funnel is None:
        return ""
    examples = []
    if kind == "bufo":
        examples = funnel.top_bufo_examples or []
    elif kind == "complaint":
        examples = funnel.top_complaint_examples or []
    for e in examples:
        text = ""
        if isinstance(e, dict):
            text = (e.get("text") or "").strip()
        elif isinstance(e, str):
            text = e.strip()
        if text:
            return text[:100] + ("…" if len(text) > 100 else "")
    return ""


# ─────────────────────────────────────────────────────────────────────
# Main entry — goal-aware explanation
# ─────────────────────────────────────────────────────────────────────

def explain(
    brand: BrandProfile,
    influencer: InfluencerProfile,
    match_breakdown: dict,
    influencer_score: InfluencerScore,
    funnel: FunnelReport | None = None,
    role: str = "brand",
    goal_override: str | None = None,
) -> str:
    """Generate a 1-2 sentence explanation tuned to the resolved campaign goal.

    `goal_override` (set by CLI `--goal sales` for what-if analysis) wins over
    `brand.campaign_goal`.
    """
    band = _strength_band(match_breakdown["match_score"])
    goal = (goal_override or brand.campaign_goal or "").strip().lower()
    lead_phrase = LEAD_TEMPLATES.get(goal, LEAD_TEMPLATES[""]).get(band)

    country_p = _COUNTRY_PHRASES.get(influencer.country, "")
    tier_p = _TIER_PHRASES.get(influencer_score.tier, "creator")
    niche = influencer.niche or "lifestyle"

    if country_p:
        lead = f"{lead_phrase}: {country_p} {tier_p} in {niche}"
    else:
        lead = f"{lead_phrase}: {tier_p} in {niche}"

    # Pick which signal to call out in the second half of the lead.
    strongest_key, _ = _strongest_dim(match_breakdown)
    if strongest_key == "funnel_buy_intent" and goal == "sales":
        lead += " — audience showing real buy-intent"
    elif strongest_key == "funnel_tufo" and goal == "awareness":
        lead += " — wide top-of-funnel reach"
    elif strongest_key == "score_engagement" and goal == "engagement":
        lead += " — strong native engagement"
    elif match_breakdown["niche_fit"] >= 70 and brand.industry:
        lead += f" — direct alignment with your {brand.industry} brand"
    elif match_breakdown["cultural_fit"] >= 70 and brand.target_country:
        lead += f" — strong cultural fit for the {brand.target_country} market"
    elif match_breakdown["cultural_fit"] >= 50:
        lead += " — solid regional fit"

    pieces = [lead + "."]

    # ── Second sentence: signals + funnel quote + risk callout ──
    signals: list[str] = []

    if match_breakdown["cultural_fit"] >= 70 and brand.target_country:
        signals.append(f"audience aligned with {brand.target_country} target")

    eng = _engagement_phrase(influencer.engagement_rate, influencer_score.tier)
    if eng:
        signals.append(eng)

    # T3.13 — pull a BUFO quote when buy-intent is the strongest signal AND
    # the goal is sales (otherwise the quote feels off-topic).
    if strongest_key == "funnel_buy_intent" and goal == "sales":
        quote = _funnel_quote(funnel, "bufo")
        if quote:
            signals.append(f'audience says: "{quote}"')

    risk_msg = _risk_warning(match_breakdown, role=role)
    if risk_msg:
        prefix = "⚠ " if "elevated" in risk_msg or "%" in risk_msg else ""
        signals.append(prefix + risk_msg)

    # T3.13 admin-only: surface complaint quote when complaint is the worst
    # risk component. Brands see the generic "elevated" line above.
    if role == "admin":
        components = (match_breakdown.get("risk_components") or {}).get("components") or {}
        if components and max(components, key=components.get) == "complaint":
            cquote = _funnel_quote(funnel, "complaint")
            if cquote:
                signals.append(f'complaint sample: "{cquote}"')

    if signals:
        pieces.append(" Signals: " + ", ".join(signals) + ".")

    return "".join(pieces)


# ─────────────────────────────────────────────────────────────────────
# T3.15 — rejection explanation
# ─────────────────────────────────────────────────────────────────────

def format_rejection(rejection: dict) -> str:
    """Convert a structured rejection record into a one-line user-facing message.

    Used by the frontend / CLI to render the `rejected[]` list cleanly.
    Falls back to `rejection["message"]` (already populated by filters.py)
    when the kind isn't recognised.
    """
    if not isinstance(rejection, dict):
        return str(rejection or "")
    msg = rejection.get("message") or ""
    if msg:
        return msg
    return rejection.get("kind", "filtered_out").replace("_", " ").capitalize()
