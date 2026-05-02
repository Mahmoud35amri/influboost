"""Engine 3 — Per-component scoring.

Each function returns a 0–100 float (or `(score, meta)` for components that
also surface provenance). Designed to work with Engine 1 alone (Tier 1
scoring). `sentiment_score` returns None when Engine 2 is absent, which
signals the caller to redistribute its weight.
"""
import sys, os
from datetime import datetime

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import (
    InfluencerProfile,
    InfluencerSentiment,
    AuthenticityReport,
    FunnelReport,
)

from .conversion_vocabulary import (
    classify_comment_intent,
    has_cta,
    count_cta_signals,
    VOCABULARY_VERSION,
)


# Tier-relative engagement bands (% range). Same numbers as Engine 1's
# `EXPECTED_ENGAGEMENT_BANDS` — duplicated here so Engine 3 stays self-contained.
EXPECTED_ENGAGEMENT_BANDS = {
    "nano":  (2.0, 7.0),
    "micro": (1.5, 4.0),
    "mid":   (1.0, 2.5),
    "macro": (0.5, 1.8),
    "mega":  (0.2, 1.2),
}

# TikTok bands operate on views/followers, not likes/followers — TT view counts
# dwarf likes, so the canonical "engagement" metric on TT is reach-based.
# Numbers anchored to public TT benchmarks (Influencer Marketing Hub 2024).
TIKTOK_VIEW_BANDS = {
    "nano":  (10.0, 60.0),
    "micro": (8.0, 50.0),
    "mid":   (5.0, 35.0),
    "macro": (3.0, 25.0),
    "mega":  (2.0, 15.0),
}


def classify_tier(followers: int) -> str:
    if followers < 1_000:        return "nano"
    if followers < 10_000:       return "micro"
    if followers < 100_000:      return "mid"
    if followers < 1_000_000:    return "macro"
    return "mega"


# ─────────────────────────────────────────────────────────────────────
# 1. Engagement — tier-relative + platform-aware + organic-only when possible.
#    Returns (score, meta) where meta surfaces:
#      - basis           "likes_comments" | "views" | "fallback"
#      - confidence      "high" | "medium" | "low" | "unknown"
#      - organic_er      ER recomputed on non-sponsored posts (when enough)
#      - shares_lift     bonus added from Post.shares signal (0..10)
# ─────────────────────────────────────────────────────────────────────

def _organic_engagement_rate(profile: InfluencerProfile) -> float | None:
    """ER recomputed across is_sponsored=False posts only. None when fewer
    than 3 organic posts contribute (sparse-data guard)."""
    posts = [p for p in (profile.posts or []) if not getattr(p, "is_sponsored", False)]
    if len(posts) < 3 or profile.followers <= 0:
        return None
    contributing = 0
    total = 0.0
    for p in posts:
        likes = getattr(p, "likes", 0) or 0
        cc = getattr(p, "comments_count", 0) or 0
        if likes <= 0 and cc <= 0:
            continue
        total += (likes + cc) / profile.followers * 100
        contributing += 1
    if contributing < 3:
        return None
    return total / contributing


def _shares_lift(profile: InfluencerProfile) -> float:
    """Bounded bonus from Post.shares. Shares per follower is the strongest
    virality proxy we capture; map avg shares/post / followers to 0..10.
    0% → 0, 0.5%+ → 10 (saturates). Sparse-data guard: needs >=3 posts with
    a non-zero share count (TT fills shares, IG often 0)."""
    posts = profile.posts or []
    if not posts or profile.followers <= 0:
        return 0.0
    share_counts = [getattr(p, "shares", 0) or 0 for p in posts]
    populated = [s for s in share_counts if s > 0]
    if len(populated) < 3:
        return 0.0
    avg = sum(populated) / len(populated)
    ratio = avg / profile.followers  # share-per-follower per post
    if ratio <= 0:
        return 0.0
    if ratio >= 0.005:  # 0.5%+ saturates
        return 10.0
    return round((ratio / 0.005) * 10, 2)


def _engagement_confidence(profile: InfluencerProfile) -> str:
    basis = (profile.engagement_rate_basis or "").strip()
    obs = profile.engagement_observed_posts or 0
    if basis == "likes+comments" and obs >= 10:
        return "high"
    if basis in ("likes+comments", "mixed") and obs >= 5:
        return "medium"
    if basis == "comments_only" and obs >= 5:
        return "medium"
    if basis in ("no_signal", "") or obs < 5:
        return "low"
    return "medium"


def _bands_score(er: float, suspect: float, healthy: float) -> float:
    """Map an engagement-rate-style metric onto the standard 0-100 curve."""
    if er <= 0:
        return 5.0
    if er >= healthy * 1.5:
        return 95.0
    if er >= healthy:
        return round(75 + ((er - healthy) / (0.5 * healthy)) * 20, 2)
    if er >= suspect:
        span = max(healthy - suspect, 0.01)
        return round(30 + ((er - suspect) / span) * 45, 2)
    return round(max(10.0, (er / suspect) * 30), 2)


def engagement_score(profile: InfluencerProfile) -> tuple[float, dict]:
    tier = classify_tier(profile.followers)
    platform = (profile.platform or "").lower()
    confidence = _engagement_confidence(profile)
    organic_er = _organic_engagement_rate(profile)

    # Platform branch — TikTok prefers views/followers when views are populated.
    if platform == "tiktok":
        posts = profile.posts or []
        view_counts = [getattr(p, "views", 0) or 0 for p in posts]
        populated_views = [v for v in view_counts if v > 0]
        if len(populated_views) >= 3 and profile.followers > 0:
            avg_views = sum(populated_views) / len(populated_views)
            view_rate = avg_views / profile.followers * 100
            suspect, healthy = TIKTOK_VIEW_BANDS.get(tier, (5.0, 30.0))
            base = _bands_score(view_rate, suspect, healthy)
            basis = "views"
            er_used = view_rate
        else:
            # No views → fall through to likes+comments path.
            er_used = organic_er if organic_er is not None else profile.engagement_rate
            suspect, healthy = EXPECTED_ENGAGEMENT_BANDS.get(tier, (1.0, 3.0))
            base = _bands_score(er_used, suspect, healthy)
            basis = "likes_comments_fallback"
    else:
        er_used = organic_er if organic_er is not None else profile.engagement_rate
        suspect, healthy = EXPECTED_ENGAGEMENT_BANDS.get(tier, (1.0, 3.0))
        base = _bands_score(er_used, suspect, healthy)
        basis = "likes_comments"

    shares_lift = _shares_lift(profile)
    raw = min(100.0, base + shares_lift)

    # Low confidence caps the score at 70 — we won't certify a creator on
    # noisy data even if the bands say so.
    if confidence == "low":
        raw = min(raw, 70.0)

    return round(raw, 2), {
        "basis": basis,
        "confidence": confidence,
        "rate_used": round(er_used, 4) if er_used else 0.0,
        "organic_er": round(organic_er, 4) if organic_er is not None else None,
        "total_er": round(profile.engagement_rate, 4),
        "shares_lift": shares_lift,
        "tier": tier,
    }


# ─────────────────────────────────────────────────────────────────────
# 2. Authenticity — fake-follower signal + (optional) fake-comment signal,
#    with a small penalty for follow-spam profiles (high following:followers).
# ─────────────────────────────────────────────────────────────────────

def _follow_pattern_penalty(profile: InfluencerProfile) -> float:
    """Follow-back farms have following >> followers. Apply up to -10 when
    the ratio is severely off. Skipped on very small accounts (noise floor)."""
    if profile.followers < 500 or profile.following <= 0:
        return 0.0
    ratio = profile.following / max(1, profile.followers)
    if ratio < 1.0 and profile.following < 7500:
        return 0.0  # normal range, no penalty
    # Map: ratio 1.0 → -3, 1.5 → -7, 2.0+ → -10. Or following>=7500 alone → -5.
    penalty = 0.0
    if profile.following >= 7500:
        penalty += 5.0
    if ratio >= 1.0:
        penalty += min(10.0, (ratio - 1.0) * 14 + 3)
    return min(10.0, penalty)


def authenticity_score(
    profile: InfluencerProfile,
    auth: AuthenticityReport | None = None,
) -> float:
    follower_signal = (1.0 - max(0.0, min(1.0, profile.fake_followers_ratio))) * 100
    follower_signal = max(0.0, follower_signal - _follow_pattern_penalty(profile))
    if auth is not None and getattr(auth, "fake_comment_ratio", -1) >= 0:
        comment_signal = (1.0 - max(0.0, min(1.0, auth.fake_comment_ratio))) * 100
        return round(0.6 * follower_signal + 0.4 * comment_signal, 2)
    return round(follower_signal, 2)


# ─────────────────────────────────────────────────────────────────────
# 3. Cultural relevance — the moat. NA audience + NA language.
# ─────────────────────────────────────────────────────────────────────

NA_COUNTRIES = {"TN", "MA", "DZ", "LY", "EG"}


def cultural_relevance_score(
    profile: InfluencerProfile,
    target_country: str = "",
    sentiment: InfluencerSentiment | None = None,
) -> float:
    """Re-anchored: baseline 25 (was 50). Generic creators no longer get free
    "moderate" verdicts — the moat metric must punish irrelevance harder.
    Bonus tracks now sum to up to +75 so a perfect Maghreb fit still hits 100.
    """
    score = 25.0  # baseline — generic-content floor

    # 3a. Audience-country alignment (up to +35). Target-country share gets
    # the strongest single boost since brands buy "audience in country X".
    if target_country and profile.audience_top_countries:
        target_share = profile.audience_top_countries.get(target_country, 0.0)
        score += target_share * 35
    elif profile.country in NA_COUNTRIES:
        score += 22  # NA-based with no specific target.

    # 3b. Post-language signal (up to +20) — Engine 1 detected language.
    if profile.posts:
        na_lang_posts = sum(
            1 for p in profile.posts
            if getattr(p, "language", "") in ("darija", "ar", "mixed")
        )
        ratio = na_lang_posts / len(profile.posts)
        score += ratio * 20

    # 3c. Engine 2 creator-side Darija signal (up to +5). Independent of E1's
    # post-language detection — E2's Darija classifier is more accurate.
    if sentiment is not None:
        creator_dr = getattr(sentiment, "darija_ratio", 0.0) or 0.0
        score += min(5.0, creator_dr * 10)  # 50%+ Darija posts saturates.

    # 3d. Audience-side Darija signal from Engine 2 (up to +15).
    # `comment_darija_ratio` is a more direct cultural-fit signal than the
    # creator's posting language — a TN creator who posts in French still
    # has a TN audience commenting in Darija.
    if sentiment is not None:
        cdr = getattr(sentiment, "comment_darija_ratio", 0.0) or 0.0
        score += min(15.0, cdr * 45)  # 33%+ Darija comments saturates.

    return round(max(0.0, min(100.0, score)), 2)


# ─────────────────────────────────────────────────────────────────────
# 4. Growth — DEPRECATED. Kept as a 0.0 stub for back-compat with any
# downstream caller that still imports `growth_score`. The scorer no
# longer computes or emits a growth axis (w_growth=0 in every profile,
# follower_growth_rate=0 for every account in the dataset). Re-introduce
# a real growth signal if/when Social Blade integration ships.
# ─────────────────────────────────────────────────────────────────────

def growth_score(profile: InfluencerProfile) -> float:
    return 0.0


# ─────────────────────────────────────────────────────────────────────
# 5. Consistency — niche stability + posting cadence variance.
# ─────────────────────────────────────────────────────────────────────

def consistency_score(profile: InfluencerProfile) -> float:
    score = 50.0

    if not profile.niche:
        score -= 15  # No detectable niche = generic to brands.

    posts = profile.posts or []

    # Cadence variance from post dates.
    dates = []
    for p in posts:
        ds = getattr(p, "date", "") or ""
        try:
            dates.append(datetime.fromisoformat(ds))
        except (ValueError, TypeError):
            continue

    if len(dates) >= 4:
        dates.sort()
        gaps_days = [
            (dates[i + 1] - dates[i]).total_seconds() / 86400
            for i in range(len(dates) - 1)
        ]
        if gaps_days:
            avg = sum(gaps_days) / len(gaps_days)
            if avg > 0:
                var = sum((g - avg) ** 2 for g in gaps_days) / len(gaps_days)
                cv = (var ** 0.5) / avg  # coefficient of variation
                if cv < 0.5:    score += 30
                elif cv < 1.0:  score += 20
                elif cv < 2.0:  score += 10
                else:           score -= 10

    # Hashtag re-use signals niche commitment.
    if posts:
        all_tags = [t.lower() for p in posts for t in (getattr(p, "hashtags", None) or [])]
        if all_tags:
            unique_ratio = len(set(all_tags)) / len(all_tags)
            if unique_ratio < 0.4:
                score += 15
            elif unique_ratio < 0.7:
                score += 5

    return round(max(0.0, min(100.0, score)), 2)


# ─────────────────────────────────────────────────────────────────────
# 6. Sentiment — Engine 2 only. Returns None when absent.
# ─────────────────────────────────────────────────────────────────────

def sentiment_score(sentiment: InfluencerSentiment | None) -> float | None:
    if sentiment is None:
        return None
    # avg_post_sentiment & avg_comment_sentiment are -1..+1.
    creator = (sentiment.avg_post_sentiment + 1) / 2
    audience = (sentiment.avg_comment_sentiment + 1) / 2
    # Audience reactions weighted higher than creator's own tone.
    blended = 0.4 * creator + 0.6 * audience
    # Volatility bonus only when Engine 2 actually populated `sentiment_consistency`.
    # A missing/None value means "no volatility signal", not "perfectly consistent",
    # so we return zero bonus rather than silently granting +10 to every score.
    raw_consistency = getattr(sentiment, "sentiment_consistency", None)
    if raw_consistency is None:
        consistency_bonus = 0.0
    else:
        consistency_bonus = max(0.0, 1.0 - float(raw_consistency)) * 0.1
    return round(min(100.0, (blended + consistency_bonus) * 100), 2)


# ─────────────────────────────────────────────────────────────────────
# 7. CONVERSION — multi-source weighted blend (the metric brands pay for).
# ─────────────────────────────────────────────────────────────────────
#
# Six sub-signals, each 0-100. Five computable from Engine 1 data alone;
# the sixth (profile_signals) waits for Playwright bio-scrape (v2).
#
# Sub-weights:
#   comment_intent      0.35   — what the audience actually says
#   cta_presence        0.20   — does the creator enable purchase paths?
#   past_collab         0.15   — has this creator sold for brands before?
#   engagement_quality  0.15   — comment depth + buying-context density
#   niche_bias          0.10   — niche-level conversion priors
#   profile_signals     0.05   — bio links, business account (v2)
#
# When a sub-signal returns None (e.g. v2 profile_signals), its weight
# redistributes pro-rata across the others. Same pattern as
# `redistribute_when_no_sentiment` for the top-level score.

CONVERSION_SUB_WEIGHTS = {
    "comment_intent":     0.35,
    "cta_presence":       0.20,
    "past_collab":        0.15,
    "engagement_quality": 0.15,
    "niche_bias":         0.10,
    "profile_signals":    0.05,
}


# Hand-curated v0 exclusion list for the past_collab sub-signal.
# Engine 1's `brand_collaborations` field is built from any @-mention in post
# captions, which over-counts featured artists, production labels, and
# personal collaborators as if they were brand sponsors. Until v1 cross-
# references an Engine 1 brand database, we filter the known non-brand
# handles for the creators in our dataset.
EXCLUDED_COLLAB_HANDLES = {
    # Saad Lamjarred — production label + featured artists / collaborators
    "playdmfofficial", "virginmusicin",
    "shehnaazgill", "nehakakkar", "sherifchadi", "tarik_lahjaily",
    "adilcharfi", "magicsneya", "iamrajatnagpal", "rana_sotal",
    "anshul300", "amitkridey", "gauravarora08", "raghav.sharma.14661",
}


# Niche-level conversion priors. Seed values defensible from public influencer
# benchmark sources (HypeAuditor, Influencer Marketing Hub). Tunable per market.
NICHE_CONVERSION_BIAS = {
    "fashion":    85,
    "beauty":     80,
    "ecommerce":  85,
    "food":       75,
    "fitness":    65,
    "lifestyle":  60,
    "tech":       55,
    "travel":     55,
    "education":  45,
    "comedy":     30,
    "music":      25,
    "news":       20,
    "politics":   15,
    "sports":     50,
    "art":        40,
    "automotive": 60,
    "default":    50,
}


def _iter_comments(profile: InfluencerProfile):
    for post in (profile.posts or []):
        for c in (getattr(post, "comments", None) or []):
            yield c


def comment_intent_subscore(
    profile: InfluencerProfile,
    sentiment: InfluencerSentiment | None = None,
    funnel: FunnelReport | None = None,
) -> float | None:
    """Share of comments expressing buy/lead intent.

    Preference order:
      v2: `funnel.buy_intent_score` (BUFO + 0.5*MUFO from Engine 2's funnel
          classifier — same definition we'd compute, but already aggregated
          and version-tagged via lexicon_version).
      v1: per-comment `conversion_intent_label` from Engine 2 sentiments.
      v0: keyword classifier from `conversion_vocabulary` (Engine 1 only).
    """
    # v2 path — funnel report has the canonical aggregate.
    if funnel is not None and getattr(funnel, "total_comments_classified", 0) >= 5:
        return round(min(100.0, funnel.buy_intent_score * 100), 2)

    # v1 path — Engine 2 already classified intent per comment.
    if sentiment is not None and getattr(sentiment, "comment_sentiments", None):
        labels: list[str] = []
        for s in sentiment.comment_sentiments:
            label = getattr(s, "conversion_intent_label", "")
            if label in ("high", "medium", "no", "none", "low"):
                labels.append("no" if label in ("none", "low") else label)
        if labels:
            high = sum(1 for l in labels if l == "high")
            med = sum(1 for l in labels if l == "medium")
            return round(min(100.0, 100 * (high * 1.0 + med * 0.5) / len(labels)), 2)

    # v0 path — keyword match against vocabulary.
    high = med = total = 0
    for c in _iter_comments(profile):
        text = getattr(c, "text", "") or ""
        if not text.strip():
            continue
        total += 1
        bucket = classify_comment_intent(text)
        if bucket == "high":
            high += 1
        elif bucket == "medium":
            med += 1

    if total < 5:
        # Too few comments to estimate intent share — return None and let the
        # weight redistribute. Avoids spurious 0s from sparse data.
        return None

    weighted = high * 1.0 + med * 0.5
    return round(min(100.0, 100 * weighted / total), 2)


def cta_presence_subscore(profile: InfluencerProfile) -> float:
    """Share of recent posts with at least one call-to-action in the caption.

    A creator who never drops CTAs converts low even if their audience would
    buy — they're not enabling the purchase path. Multiple CTAs in one caption
    don't count more than one (would over-reward spammy posters).
    """
    posts = profile.posts or []
    if not posts:
        return 0.0

    posts_with_cta = sum(1 for p in posts if has_cta(getattr(p, "text", "") or ""))
    ratio = posts_with_cta / len(posts)
    return round(100 * ratio, 2)


def past_collab_subscore(profile: InfluencerProfile) -> float:
    """Number of distinct brand collaborations detected in recent posts, lifted
    by any explicitly disclosed sponsored posts.

    Brands repeat with creators who convert — collab count is a market-tested
    proxy for past conversion performance. Filters out self-mentions (the
    influencer's own handle / variations) and known non-brand handles.

    `sponsored_posts_count` is a separate, stronger signal: a post with the
    `paid_partnership` flag, a TT branded-content disclosure, or an explicit
    `#ad` / `#sponsored` hashtag is ground truth that the creator HAS done
    paid work, regardless of whether we recognised the brand handle.
    """
    own = (profile.username or "").lower().strip("@")
    filtered = [
        h for h in (profile.brand_collaborations or [])
        if h
        and (not own or h.lower().strip("@") != own)
        and h.lower().strip("@") not in EXCLUDED_COLLAB_HANDLES
    ]

    # Brand-handle component: 0 → 0, 1 → 20, 3 → 60, 5+ → 100. Linear.
    handle_score = min(100.0, len(filtered) * 20)
    # Sponsored-disclosure bonus: each sponsored post adds 10, capped at 30
    # so it can't single-handedly max the score (cap leaves room for the
    # handle signal to matter).
    sponsored_bonus = min(30.0, (profile.sponsored_posts_count or 0) * 10)
    return round(min(100.0, handle_score + sponsored_bonus), 2)


def engagement_quality_subscore(profile: InfluencerProfile) -> float:
    """Composite of comment-depth + buying-context-word density.

    Two sub-signals:
      - Comment-to-like ratio: high comments-per-like = active discussion.
        Healthy band ~0.01-0.05 (1-5 comments per 100 likes).
      - Medium-intent comment density: comments that mention products,
        ask for tags, express desire — without explicit "how much".
    """
    posts = profile.posts or []
    if not posts:
        return 50.0  # Neutral baseline when we can't observe.

    # Sub-signal A: comment-to-like ratio (post-level avg).
    ratios = []
    for p in posts:
        likes = getattr(p, "likes", 0) or 0
        cc = getattr(p, "comments_count", 0) or 0
        if likes >= 20:  # Filter out micro-posts that distort the ratio.
            ratios.append(cc / likes)

    if ratios:
        avg_ratio = sum(ratios) / len(ratios)
        # Map: 0 → 30, 0.02 (healthy) → 70, 0.05+ → 95. Saturate above.
        if avg_ratio <= 0:
            ratio_score = 30.0
        elif avg_ratio >= 0.05:
            ratio_score = 95.0
        elif avg_ratio >= 0.02:
            ratio_score = 70 + ((avg_ratio - 0.02) / 0.03) * 25
        else:
            ratio_score = 30 + (avg_ratio / 0.02) * 40
    else:
        ratio_score = 50.0

    # Sub-signal B: medium-intent comment share (proxy for "warm" engagement).
    med = total = 0
    for c in _iter_comments(profile):
        text = (getattr(c, "text", "") or "").strip()
        if not text:
            continue
        total += 1
        if classify_comment_intent(text) == "medium":
            med += 1

    # Map medium-intent comment share to 0-100 with explicit anchors:
    #   0%   medium → 0   (no warm engagement)
    #   25%+ medium → 100 (saturated; brand-launch-grade audience)
    # Linear between. Sparse-data guard returns neutral 50 when <5 comments.
    if total >= 5:
        share = med / total
        if share <= 0:
            med_share_score = 0.0
        elif share >= 0.25:
            med_share_score = 100.0
        else:
            med_share_score = round((share / 0.25) * 100, 2)
    else:
        med_share_score = 50.0

    # 60/40 blend favoring the structural ratio over the keyword-derived share.
    return round(0.6 * ratio_score + 0.4 * med_share_score, 2)


def niche_bias_subscore(profile: InfluencerProfile) -> float:
    """Static priors per niche. Fashion/beauty/ecom convert best; comedy/news/
    politics convert worst. Values from public influencer-marketing benchmarks."""
    niche = (profile.niche or "").lower().strip()
    return float(NICHE_CONVERSION_BIAS.get(niche, NICHE_CONVERSION_BIAS["default"]))


def profile_signals_subscore(profile: InfluencerProfile) -> float | None:
    """Bio-derived signals: visible email, link-in-bio target, business-account
    markers. Bio is empty in the current EnsembleData feed (privacy limit),
    so v0 returns None and the weight redistributes. Lit up when Playwright
    public-page scrape lands in v2.
    """
    bio = (profile.bio or "").strip()
    if not bio:
        return None

    score = 30.0  # Has a bio at all = mild positive.

    # Email visible → brand-friendly.
    if "@" in bio and "." in bio.split("@")[-1][:30]:
        score += 25

    # Link / shop indicators.
    bio_l = bio.lower()
    if any(t in bio_l for t in ("linktr.ee", "shop", "store", ".com", ".tn", ".ma", "linkin.bio")):
        score += 25

    # DM-for-orders / business-call markers.
    if any(t in bio_l for t in ("dm to order", "dm pour", "للطلب", "contact:", "collab")):
        score += 20

    return round(min(100.0, score), 2)


def conversion_score(
    profile: InfluencerProfile,
    sentiment: InfluencerSentiment | None = None,
    funnel: FunnelReport | None = None,
) -> tuple[float, dict]:
    """Aggregate conversion signal — weighted blend of 6 sub-signals, then
    a brand-risk discount based on `funnel.complaint_ratio`.

    Brand-risk: a creator with high BUFO but also 20% complaint comments is
    a brand-safety landmine. We multiply the blended score by
    `(1 - complaint_ratio)` so a 25% complaint rate clips conversion by 25%.

    Returns `(score, provenance)` where provenance surfaces sub-signals,
    redistribution metadata, and the applied risk discount. The scorer
    wires `provenance` into the output JSON for transparency.
    """
    raw = {
        "comment_intent":     comment_intent_subscore(profile, sentiment, funnel),
        "cta_presence":       cta_presence_subscore(profile),
        "past_collab":        past_collab_subscore(profile),
        "engagement_quality": engagement_quality_subscore(profile),
        "niche_bias":         niche_bias_subscore(profile),
        "profile_signals":    profile_signals_subscore(profile),
    }

    # Pro-rata redistribution of the weight of any None sub-signal.
    present = {k: v for k, v in raw.items() if v is not None}
    missing_keys = [k for k, v in raw.items() if v is None]

    if not present:
        return 0.0, {
            "subscores": raw,
            "fell_back": missing_keys,
            "vocabulary_version": VOCABULARY_VERSION,
            "complaint_ratio": None,
            "risk_discount_applied": 0.0,
        }

    present_weight_sum = sum(CONVERSION_SUB_WEIGHTS[k] for k in present)
    factor = 1.0 / present_weight_sum if present_weight_sum > 0 else 1.0
    effective_weights = {k: CONVERSION_SUB_WEIGHTS[k] * factor for k in present}

    pre_risk = sum(effective_weights[k] * present[k] for k in present)

    # Brand-risk discount. Only applied when the funnel report classified
    # at least 5 comments — sparse data makes complaint_ratio noisy.
    complaint_ratio = None
    discount = 0.0
    if funnel is not None and getattr(funnel, "total_comments_classified", 0) >= 5:
        complaint_ratio = max(0.0, min(1.0, funnel.complaint_ratio))
        discount = round(complaint_ratio, 4)
    final = pre_risk * (1.0 - discount)

    provenance = {
        "subscores": {k: (round(v, 2) if v is not None else None) for k, v in raw.items()},
        "sub_weights_effective": {k: round(w, 4) for k, w in effective_weights.items()},
        "fell_back": missing_keys,
        "vocabulary_version": VOCABULARY_VERSION,
        "lexicon_version": getattr(funnel, "lexicon_version", None) if funnel is not None else None,
        "complaint_ratio": complaint_ratio,
        "pre_risk_score": round(min(100.0, pre_risk), 2),
        "risk_discount_applied": discount,
    }

    return round(min(100.0, final), 2), provenance
