"""Engine 3 — Verdict text generator.

Per the visibility model in `theme3.md`, influencers see *interpreted feedback*,
never raw numbers. This module maps numeric component scores to plain-language
verdicts: a label (e.g. "healthy") + short explanatory text.

The hub UI reads `to_verdict(component, score)` and shows the text directly.
The same module also picks the weakest component to surface improvement tips.
"""


# Each band: (min_score_inclusive, label, text). Sorted high-to-low — first match wins.
VERDICT_BANDS: dict[str, list[tuple[float, str, str]]] = {
    "engagement": [
        (75, "healthy",  "Your engagement rate is healthy for your tier."),
        (45, "average",  "Your engagement is OK but below the median for your tier."),
        ( 0, "concern",  "Your engagement is below what brands expect — try changing post timing or content style."),
    ],
    "authenticity": [
        (75, "trusted",  "Your audience signals look organic."),
        (45, "mixed",    "Some signals suggest inactive or low-quality followers."),
        ( 0, "concern",  "Authenticity signals concern us — see the improvement guide."),
    ],
    "cultural_relevance": [
        (70, "strong",   "Your content speaks directly to a North African audience."),
        (45, "moderate", "Some North African signals, but content reads as generic for the region."),
        ( 0, "weak",     "Your audience-country signal is weak — locals follow you, but the brand-facing match looks generic."),
    ],
    "growth": [
        (60, "growing",  "Engagement velocity suggests you're trending up."),
        (40, "steady",   "Engagement is stable — neither growing nor declining."),
        ( 0, "declining","Recent posts engage less than older ones — refresh your format."),
    ],
    "consistency": [
        (65, "consistent", "You post in a clear niche with steady cadence."),
        (40, "mixed",      "Your niche is detectable but your cadence varies."),
        ( 0, "scattered",  "No clear niche signal — brands struggle to fit you."),
    ],
    "sentiment": [
        (70, "positive",   "Your audience reactions are warm and consistent."),
        (45, "mixed",      "Audience reactions are mixed — some posts land, others don't."),
        ( 0, "concern",    "Negative reactions outweigh positive in recent posts."),
    ],
    "conversion": [
        (60, "high_intent_audience", "Your audience asks buying questions — brands convert with you."),
        (30, "browsing_audience",    "Your audience engages but rarely signals purchase intent."),
        ( 0, "vanity_engagement_only", "Your audience likes you but doesn't ask to buy. Brand campaigns will under-convert."),
    ],
    "overall": [
        (70, "strong",     "You're a strong fit for premium brand campaigns."),
        (50, "promising",  "You're an emerging match — growing brands will be interested."),
        (30, "developing", "Keep building — focus on the weakest area first."),
        ( 0, "needs_work", "Core gaps to address before brands match."),
    ],
}


def to_verdict(component: str, score: float | None) -> dict:
    """Returns {"label": ..., "text": ..., "score_band": "high"|"medium"|"low"}.
    The score_band is for traffic-light coloring without exposing raw numbers."""
    if score is None:
        return {"label": "pending", "text": "Score not yet available.", "score_band": "unknown"}

    bands = VERDICT_BANDS.get(component, VERDICT_BANDS["overall"])
    last_idx = len(bands) - 1
    for idx, (threshold, label, text) in enumerate(bands):
        if score >= threshold:
            # Map first-band → high, mid → medium, last → low for traffic-light.
            if idx == 0:
                color = "high"
            elif idx == last_idx:
                color = "low"
            else:
                color = "medium"
            return {"label": label, "text": text, "score_band": color}

    # Should never reach here (last band has threshold 0).
    last = bands[-1]
    return {"label": last[1], "text": last[2], "score_band": "low"}


def weakest_component(scores: dict) -> str:
    """Return the name of the lowest-scoring component, ignoring `overall`
    and any None values (e.g. missing sentiment). Used by the hub UI to
    pick which improvement tip to show first."""
    candidates = {
        k: v
        for k, v in scores.items()
        if k != "overall" and v is not None
    }
    if not candidates:
        return ""
    return min(candidates.items(), key=lambda x: x[1])[0]
