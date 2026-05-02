"""Role-scoped field filtering.

The same backing JSON is rendered three different ways depending on who's
asking. Influencer-side never sees raw numbers (visibility model from
theme3.md); brand-side sees scores but not the influencer's "weakest area"
advice; admin sees everything raw.
"""
from __future__ import annotations

from typing import Literal

from engine3.components import EXCLUDED_COLLAB_HANDLES

Role = Literal["influencer", "brand", "admin"]


def _count_brand_collabs_filtered(profile: dict) -> int:
    """Mirror engine3's past_collab filter so the admin UI can show
    'detected vs counted' without duplicating the rule.
    """
    own = (profile.get("username") or "").lower().strip("@")
    n = 0
    for h in (profile.get("brand_collaborations") or []):
        if not h:
            continue
        norm = h.lower().strip("@")
        if (not own or norm != own) and norm not in EXCLUDED_COLLAB_HANDLES:
            n += 1
    return n


# Per-component verdict text shown to influencer when it's their weakest area.
# Two-line max, plain language, no jargon.
WEAKEST_ADVICE: dict[str, str] = {
    "engagement": (
        "Your engagement rate is below the band brands expect for your tier. "
        "Try posting at peak local hours and tightening your hook in the first 2 seconds."
    ),
    "authenticity": (
        "Some signals suggest inactive or low-quality followers. "
        "Avoid follow-for-follow campaigns; focus on real audience growth via niche content."
    ),
    "cultural_relevance": (
        "Your content reads as generic for the Maghreb market. "
        "Mix in Darija captions and tag local landmarks/events to lift cultural fit."
    ),
    "growth": (
        "We don't yet have a strong growth signal for you. "
        "Posting consistently for 3-4 weeks gives us the data we need to score this fairly."
    ),
    "consistency": (
        "Your niche reads as scattered or your cadence is uneven. "
        "Pick 2-3 hashtag families and post on a steady weekly rhythm."
    ),
    "sentiment": (
        "Your audience reactions are mixed. "
        "Reply more to comments and avoid divisive topics that split your following."
    ),
    "conversion": (
        "Your audience engages but rarely signals purchase intent. "
        "Add clear calls-to-action (link in bio, code XYZ, DM to order) to your captions."
    ),
}


def _summarize_audience(d: dict | None) -> dict:
    """Return only the top entry of an audience dict — used for influencer view."""
    if not d:
        return {}
    top_key = max(d, key=d.get)
    return {top_key: d[top_key]}


def filter_for_role(payload: dict, role: Role) -> dict:
    """Take a raw `{profile, score, verdicts, weakest_component, ...}` payload
    and return the role-scoped version.
    """
    profile = payload.get("profile", {}) or {}
    score = payload.get("score", {}) or {}
    verdicts = payload.get("verdicts", {}) or {}
    weakest = payload.get("weakest_component", "") or ""

    if role == "admin":
        # Pass everything through, but derive the post-filter brand-collab count
        # so the UI can honestly show "Detected · N · Counted · M".
        admin_profile = dict(profile)
        admin_profile["brand_collaborations_counted"] = _count_brand_collabs_filtered(profile)
        return {
            "role": "admin",
            "profile": admin_profile,
            "score": score,
            "verdicts": verdicts,
            "weakest_component": weakest,
            "weight_profile_used": payload.get("weight_profile_used"),
            "sentiment_available": payload.get("sentiment_available"),
            "funnel_available": payload.get("funnel_available", False),
            "engagement_confidence": payload.get("engagement_confidence", "unknown"),
            "engagement_meta": payload.get("engagement_meta", {}),
            "conversion_provenance": payload.get("conversion_provenance", {}),
            "audience_examples": payload.get("audience_examples", {}),
            "hidden": payload.get("hidden", False),
        }

    if role == "brand":
        return {
            "role": "brand",
            "profile": {
                "username": profile.get("username"),
                "platform": profile.get("platform"),
                "full_name": profile.get("full_name"),
                "bio": profile.get("bio"),
                "niche": profile.get("niche"),
                "country": profile.get("country"),
                "city": profile.get("city"),
                "followers": profile.get("followers"),
                "engagement_rate": profile.get("engagement_rate"),
                "audience_top_countries": profile.get("audience_top_countries"),
                "audience_age_split": _summarize_audience(profile.get("audience_age_split")),
                "audience_gender_split": profile.get("audience_gender_split"),
                "brand_collaborations": profile.get("brand_collaborations", []),
                "recent_captions": [
                    (p.get("text") or "")[:160]
                    for p in (profile.get("posts") or [])[:3]
                ],
            },
            "score": {
                "overall_score": score.get("overall_score"),
                "conversion_score": score.get("conversion_score"),
                "tier": score.get("tier"),
            },
            "verdicts": {
                "overall": verdicts.get("overall"),
                "conversion": verdicts.get("conversion"),
                "cultural_relevance": verdicts.get("cultural_relevance"),
                "authenticity": verdicts.get("authenticity"),
                "engagement": verdicts.get("engagement"),
            },
        }

    # role == "influencer" — never raw numbers.
    conv_prov = payload.get("conversion_provenance", {}) or {}
    audience_ex = payload.get("audience_examples", {}) or {}
    bufo_examples = audience_ex.get("bufo") or []
    complaint_ratio = conv_prov.get("complaint_ratio")

    influencer_payload = {
        "role": "influencer",
        "profile": {
            "username": profile.get("username"),
            "full_name": profile.get("full_name"),
            "platform": profile.get("platform"),
            "niche": profile.get("niche"),
            "country": profile.get("country"),
            "city": profile.get("city"),
            "tier": score.get("tier"),
            "followers_rounded": _round_followers(profile.get("followers", 0)),
            "post_count": len(profile.get("posts") or []),
            "comment_count": sum(
                len(p.get("comments") or []) for p in (profile.get("posts") or [])
            ),
        },
        "verdicts": verdicts,  # all labels + plain-language text, no numbers
        "weakest_component": weakest,
        "weakest_advice": WEAKEST_ADVICE.get(weakest, ""),
        # Engine 3 signal flags surfaced as plain-language hints — never raw numbers.
        "engagement_confidence": payload.get("engagement_confidence", "unknown"),
        "funnel_available": payload.get("funnel_available", False),
        # Top BUFO sample (truncated text + count) so the creator can SEE the
        # comments brands are buying. Three picks max, no IDs.
        "audience_buy_intent": [
            {"text": (e.get("text") or "")[:120]}
            for e in bufo_examples[:3]
            if (e.get("text") or "").strip()
        ],
        "complaint_signal": (
            "high" if (complaint_ratio is not None and complaint_ratio >= 0.10)
            else "low" if complaint_ratio is not None
            else "unknown"
        ),
    }
    return influencer_payload


def _round_followers(n: int) -> str:
    if n is None or n <= 0:
        return "0"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)
