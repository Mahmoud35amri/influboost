"""
Shared data models between all engines.
Engine 1 (Data Collection) produces: InfluencerProfile
Engine 2 (NLP/Sentiment) consumes posts/comments, produces: SentimentResult
Engine 3 (Scoring) consumes both, produces: InfluencerScore
Engine 4 (Matching) consumes brand + scored influencers, produces: MatchResult
"""

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime


# ─────────────────────────────────────────────
# ENGINE 1 OUTPUT — What YOU produce
# ─────────────────────────────────────────────

@dataclass
class Comment:
    comment_id: str                # unique ID — needed for Engine 2 sentiment linking
    author: str
    text: str
    likes: int = 0
    date: str = ""


@dataclass
class Post:
    post_id: str
    text: str                      # caption text
    media_type: str = "image"      # "image", "video", "carousel", "reel"
    likes: int = 0
    comments_count: int = 0
    shares: int = 0
    views: int = 0                 # critical for TikTok/Reels
    date: str = ""
    comments: list[Comment] = field(default_factory=list)
    hashtags: list[str] = field(default_factory=list)
    language: str = ""             # detected language: "ar", "fr", "darija", "mixed"
    is_sponsored: bool = False     # paid_partnership / branded_content / hashtag-disclosed
    post_url: str = ""             # canonical platform URL — empty when shortcode/aweme_id missing


@dataclass
class InfluencerProfile:
    username: str
    platform: str                  # "instagram", "tiktok", "youtube"
    full_name: str = ""
    bio: str = ""
    followers: int = 0
    following: int = 0
    total_posts: int = 0
    engagement_rate: float = 0.0   # per-post avg of (likes+comments)/denominator * 100
    # ── Engagement provenance — so consumers know what the rate is built on ──
    engagement_rate_basis: str = ""        # "likes+comments" | "comments_only" | "mixed" | "no_signal"
    engagement_observed_posts: int = 0     # # of posts that actually contributed to engagement_rate
    avg_likes: float = 0.0                  # avg across visible-likes posts only
    avg_comments: float = 0.0
    follower_growth_rate: float = 0.0  # % growth over last 30 days
    fake_followers_ratio: float = 0.0   # 0-1, estimated % of fake followers
    country: str = ""              # "TN", "MA", "DZ", "LY"
    city: str = ""
    niche: str = ""                # "fashion", "food", "tech", "comedy", etc.
    # ── Audience demographics (from API) ──
    audience_age_split: dict = field(default_factory=dict)    # {"18-24": 0.35, "25-34": 0.40, ...}
    audience_gender_split: dict = field(default_factory=dict) # {"male": 0.45, "female": 0.55}
    audience_top_countries: dict = field(default_factory=dict) # {"TN": 0.60, "MA": 0.20, ...}
    # ── Collaboration history ──
    brand_collaborations: list[str] = field(default_factory=list)  # detected brand mentions/tags
    sponsored_posts_count: int = 0  # # of recent posts flagged as sponsored
    posts: list[Post] = field(default_factory=list)  # last 20-50 posts
    scraped_at: str = field(default_factory=lambda: datetime.now().isoformat())


# ─────────────────────────────────────────────
# ENGINE 2 OUTPUT — What YOUR TEAMMATE produces
# ─────────────────────────────────────────────

@dataclass
class SentimentResult:
    """Sentiment for a single post or comment."""
    text_id: str                   # matches Post.post_id or Comment.comment_id
    text_snippet: str              # first 100 chars for reference
    sentiment_score: float         # -1.0 (very negative) to +1.0 (very positive)
    sentiment_label: str           # "positive", "negative", "neutral"
    text_kind: str = "post"        # "post" | "comment" — so Engine 3 knows which is which
    parent_post_id: str = ""       # if text_kind=="comment", links back to the post
    confidence: float = 0.0        # model confidence 0-1
    language_detected: str = ""    # "darija", "arabic", "french", "mixed"
    # ── Intent / funnel-stage classification (comments only; posts → "") ──
    intent_label: str = ""         # "TUFO" | "MUFO" | "BUFO" | "complaint" | "off_topic" | "none" | ""
    intent_confidence: float = 0.0 # rule or model confidence 0-1
    intent_source: str = ""        # "rules" | "model" — which classifier produced the label
    # Engine 3 consumes this collapsed-vocabulary view of `intent_label`:
    # BUFO→"high", MUFO→"medium", everything else→"no". Kept as a separate
    # field so engine 3's per-comment loop doesn't have to know funnel stages.
    conversion_intent_label: str = ""  # "high" | "medium" | "no" | ""


@dataclass
class InfluencerSentiment:
    """Aggregated sentiment for an influencer's content + audience."""
    username: str
    platform: str
    avg_post_sentiment: float = 0.0       # average across all posts
    avg_comment_sentiment: float = 0.0    # what the audience feels
    sentiment_consistency: float = 0.0    # std dev — lower = more consistent
    darija_ratio: float = 0.0             # % of posts in Darija
    comment_darija_ratio: float = 0.0    # % of audience comments in Darija
    post_sentiments: list[SentimentResult] = field(default_factory=list)
    comment_sentiments: list[SentimentResult] = field(default_factory=list)  # audience reactions


@dataclass
class AuthenticityReport:
    """Per-influencer authenticity heuristics output (sibling of InfluencerSentiment).

    Engine 3 reads `fake_comment_ratio` for `authenticity_score`.
    """
    username: str
    platform: str
    fake_comment_ratio: float = 0.0
    suspicious_comment_count: int = 0
    total_comments: int = 0
    rules_applied: list[str] = field(default_factory=list)
    rules_skipped: list[str] = field(default_factory=list)
    per_post_ratios: dict = field(default_factory=dict)  # post_id → ratio


@dataclass
class FunnelReport:
    """Per-influencer funnel-stage breakdown of audience comments.

    Sibling of AuthenticityReport. Engine 3 reads `buy_intent_score` for
    `conversion_score`. Engine 4 reads per-stage ratios + top-examples to
    explain why a brand+influencer match is strong or weak.
    """
    username: str
    platform: str
    # Per-stage ratios (sum to ~1.0 across classified comments)
    bufo_ratio: float = 0.0          # bottom-funnel: explicit buy intent
    mufo_ratio: float = 0.0          # mid-funnel: consideration / questions
    tufo_ratio: float = 0.0          # top-funnel: awareness / affinity
    complaint_ratio: float = 0.0     # negative product/service feedback
    off_topic_ratio: float = 0.0     # tag-spam / follow-back / unrelated
    none_ratio: float = 0.0          # genuinely unclassifiable
    # Headline conversion signal for engine 3
    buy_intent_score: float = 0.0    # bufo + 0.5*mufo, range 0-1
    # Counts
    total_comments_classified: int = 0
    rules_only_count: int = 0        # # of comments labelled by lexicon rules
    model_fallback_count: int = 0    # # of comments escalated to Atlas-Chat
    # Per-post stage breakdown — { post_id: {bufo: x, mufo: y, ...} }
    per_post_funnel: dict = field(default_factory=dict)
    # Top-confidence comment examples for engine 4 explanations + dashboard
    top_bufo_examples: list = field(default_factory=list)       # [{text, post_id, confidence}]
    top_mufo_examples: list = field(default_factory=list)
    top_complaint_examples: list = field(default_factory=list)
    # Lexicon version for cache-busting and audit trails
    lexicon_version: str = "v1"


# ─────────────────────────────────────────────
# ENGINE 3 OUTPUT — Scoring (Day 2)
# ─────────────────────────────────────────────

@dataclass
class InfluencerScore:
    username: str
    platform: str
    overall_score: float = 0.0          # 0-100
    engagement_score: float = 0.0       # from Engine 1 data
    authenticity_score: float = 0.0     # fake follower detection
    sentiment_score: float = 0.0        # from Engine 2 data
    growth_score: float = 0.0           # follower growth trajectory
    cultural_relevance: float = 0.0     # Darija usage, local content
    consistency_score: float = 0.0      # niche consistency
    conversion_score: float = 0.0       # multi-source buy-intent signal
    tier: str = ""                      # "nano", "micro", "mid", "macro", "mega"


# ─────────────────────────────────────────────
# ENGINE 3 CONFIG — Cultural Weight Profiles
# ─────────────────────────────────────────────

@dataclass
class CulturalWeightProfile:
    """Different weight configs per market/season. Plugged into Engine 3."""
    name: str                           # "tunisia_ramadan", "morocco_default", etc.
    country: str = ""                   # "TN", "MA", "DZ", "LY", "ALL"
    season: str = "default"             # "default", "ramadan", "eid", "summer"
    w_engagement: float = 0.25
    w_sentiment: float = 0.20
    w_growth: float = 0.15
    w_authenticity: float = 0.15
    w_cultural: float = 0.10
    w_consistency: float = 0.15           # niche consistency weight
    w_conversion: float = 0.0             # multi-source buy-intent signal


# ─────────────────────────────────────────────
# ENGINE 4 OUTPUT — Matching (Day 2)
# ─────────────────────────────────────────────

@dataclass
class BrandProfile:
    brand_name: str
    website_url: str = ""
    # ── Social handles ──
    instagram_handle: str = ""
    tiktok_handle: str = ""
    youtube_handle: str = ""
    facebook_url: str = ""
    linkedin_url: str = ""
    # ── Core brand identity ──
    industry: str = ""                  # "fashion", "food", "telecom", etc.
    target_audience_age: str = ""       # "18-25", "25-35"
    target_audience_gender: str = ""    # "male", "female", "all"
    target_country: str = ""            # "TN", "MA", "DZ"
    brand_tone: str = ""               # "luxury", "fun", "educational"
    campaign_goal: str = ""             # "awareness", "sales", "engagement"
    budget_range: str = ""              # "low", "medium", "high"
    # ── Auto-detected from website scraping ──
    description: str = ""               # from meta description / about page
    logo_url: str = ""                  # extracted from website if found
    keywords: list[str] = field(default_factory=list)   # extracted keywords
    content_categories: list[str] = field(default_factory=list)  # detected categories
    excluded_handles: list[str] = field(default_factory=list)  # competitor IG/TT handles brand wants to avoid (Engine 4 hard-rejects creators with overlapping prior collabs)
    # ── Auto-detected from social scraping ──
    posting_frequency: float = 0.0      # posts per week on socials
    avg_engagement_rate: float = 0.0    # brand's own social engagement
    social_followers: int = 0           # total followers across platforms
    content_style: str = ""             # detected from social posts
    # ── Meta ──
    auto_detected: bool = False         # True if built via auto-detection
    scraped_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class MatchResult:
    brand_name: str
    influencer_username: str
    platform: str
    match_score: float = 0.0            # 0-100 cosine similarity
    predicted_roi: float = 0.0
    cultural_fit: float = 0.0
    risk_score: float = 0.0             # lower = safer
    niche_fit: float = 0.0              # content niche alignment score
    explanation: str = ""               # why this match works
    roi_confidence: str = ""             # "high" | "medium" | "low" | "unknown" — engagement-confidence-derived ROI band


# ─────────────────────────────────────────────
# NESTED DESERIALIZATION — from_dict classmethods
# ─────────────────────────────────────────────

# Classes with nested dataclasses need custom from_dict methods
# so that JSON loading reconstructs the full object tree.

@classmethod  # type: ignore[misc]
def _comment_from_dict(cls, data: dict) -> "Comment":
    return Comment(**data)

Comment.from_dict = _comment_from_dict  # type: ignore[attr-defined]


@classmethod  # type: ignore[misc]
def _post_from_dict(cls, data: dict) -> "Post":
    data = dict(data)  # shallow copy
    data["comments"] = [Comment.from_dict(c) for c in data.get("comments", [])]  # type: ignore[attr-defined]
    return Post(**data)

Post.from_dict = _post_from_dict  # type: ignore[attr-defined]


@classmethod  # type: ignore[misc]
def _profile_from_dict(cls, data: dict) -> "InfluencerProfile":
    data = dict(data)
    data["posts"] = [Post.from_dict(p) for p in data.get("posts", [])]  # type: ignore[attr-defined]
    return InfluencerProfile(**data)

InfluencerProfile.from_dict = _profile_from_dict  # type: ignore[attr-defined]


@classmethod  # type: ignore[misc]
def _sentiment_result_from_dict(cls, data: dict) -> "SentimentResult":
    return SentimentResult(**data)

SentimentResult.from_dict = _sentiment_result_from_dict  # type: ignore[attr-defined]


@classmethod  # type: ignore[misc]
def _influencer_sentiment_from_dict(cls, data: dict) -> "InfluencerSentiment":
    data = dict(data)
    data["post_sentiments"] = [SentimentResult.from_dict(s) for s in data.get("post_sentiments", [])]  # type: ignore[attr-defined]
    data["comment_sentiments"] = [SentimentResult.from_dict(s) for s in data.get("comment_sentiments", [])]  # type: ignore[attr-defined]
    return InfluencerSentiment(**data)

InfluencerSentiment.from_dict = _influencer_sentiment_from_dict  # type: ignore[attr-defined]


@classmethod  # type: ignore[misc]
def _authenticity_report_from_dict(cls, data: dict) -> "AuthenticityReport":
    return AuthenticityReport(**data)

AuthenticityReport.from_dict = _authenticity_report_from_dict  # type: ignore[attr-defined]


@classmethod  # type: ignore[misc]
def _funnel_report_from_dict(cls, data: dict) -> "FunnelReport":
    return FunnelReport(**data)

FunnelReport.from_dict = _funnel_report_from_dict  # type: ignore[attr-defined]


@classmethod  # type: ignore[misc]
def _brand_profile_from_dict(cls, data: dict) -> "BrandProfile":
    return BrandProfile(**data)

BrandProfile.from_dict = _brand_profile_from_dict  # type: ignore[attr-defined]


@classmethod  # type: ignore[misc]
def _influencer_score_from_dict(cls, data: dict) -> "InfluencerScore":
    return InfluencerScore(**data)

InfluencerScore.from_dict = _influencer_score_from_dict  # type: ignore[attr-defined]


@classmethod  # type: ignore[misc]
def _match_result_from_dict(cls, data: dict) -> "MatchResult":
    return MatchResult(**data)

MatchResult.from_dict = _match_result_from_dict  # type: ignore[attr-defined]


# ─────────────────────────────────────────────
# SERIALIZATION — Save/load between engines
# ─────────────────────────────────────────────

def to_json(obj, filepath: str):
    """Save any dataclass to a JSON file."""
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(asdict(obj), f, ensure_ascii=False, indent=2)


def from_json(cls, filepath: str):
    """Load a dataclass from a JSON file. Handles nested dataclasses if cls has from_dict."""
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    if hasattr(cls, "from_dict"):
        return cls.from_dict(data)
    return cls(**data)


def to_json_list(objects: list, filepath: str):
    """Save a list of dataclass objects to a JSON file."""
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump([asdict(obj) for obj in objects], f, ensure_ascii=False, indent=2)


def from_json_list(cls, filepath: str):
    """Load a list of dataclass objects from a JSON file. Handles nested dataclasses."""
    with open(filepath, "r", encoding="utf-8") as f:
        data_list = json.load(f)
    if hasattr(cls, "from_dict"):
        return [cls.from_dict(d) for d in data_list]
    return [cls(**d) for d in data_list]
