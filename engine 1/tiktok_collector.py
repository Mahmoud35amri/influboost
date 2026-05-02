"""
Engine 1 — TikTok Collector
Scrapes TikTok influencer profiles, posts, and comments via EnsembleData API.

Cost-aware: every API helper checks engine 1/.cache/ before paying units.
Brand enrichment passes fetch_comments=False to skip per-post comment calls.
"""
import sys, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ensembledata.api import EDClient
from . import cache
from .config import API_TOKEN, DEFAULT_POST_COUNT, DEFAULT_COMMENT_COUNT, log
from .quota import QuotaExhaustedError
from .utils import (
    safe_get, compute_engagement_rate_v2, derive_audience_gender_split,
    extract_hashtags, timestamp_to_iso, extract_mentions,
    infer_niche, infer_location, infer_audience, infer_audience_countries,
    infer_fake_follower_ratio, infer_growth_rate_proxy,
    split_age_range_to_buckets, gender_signal_to_split, detect_language,
    has_sponsored_hashtag,
)
from models import InfluencerProfile, Post, Comment


# ─────────────────────────────────────────────
# ERROR HANDLING
# ─────────────────────────────────────────────

def _check_quota_error(exc: Exception) -> None:
    msg = str(exc)
    if "495" in msg or "daily units" in msg.lower():
        raise QuotaExhaustedError(
            "EnsembleData daily unit cap reached (error 495). "
            "Wait until tomorrow or upgrade plan."
        ) from exc


# ─────────────────────────────────────────────
# LOW-LEVEL API WRAPPERS (cached)
# ─────────────────────────────────────────────

def _fetch_user_info(client: EDClient, username: str) -> dict | None:
    """Cost: 1 unit. Cached."""
    params = {"username": username}
    cached = cache.get("tt_user_info", params)
    if cached is not None:
        log.info(f"[cache] TT user_info @{username}")
        return cached
    try:
        res = client.tiktok.user_info_from_username(username=username)
        data = safe_get(res.data, "userInfo", default=res.data)
        cache.put("tt_user_info", params, data)
        return data
    except Exception as e:
        _check_quota_error(e)
        log.error(f"TT user_info failed for '{username}': {e}")
        return None


def _fetch_user_posts(client: EDClient, username: str, depth: int = 1) -> list:
    """Cost: 1 + depth units (10 posts per depth). Cached."""
    params = {"username": username, "depth": depth}
    cached = cache.get("tt_user_posts", params)
    if cached is not None:
        log.info(f"[cache] TT user_posts @{username} (depth={depth})")
        return cached
    try:
        res = client.tiktok.user_posts_from_username(username=username, depth=depth)
        data = res.data
        items = (
            safe_get(data, "itemList", default=None)
            or safe_get(data, "data", default=None)
            or (data if isinstance(data, list) else [])
        )
        cache.put("tt_user_posts", params, items)
        return items
    except Exception as e:
        _check_quota_error(e)
        log.error(f"TT user_posts failed for '{username}': {e}")
        return []


def _fetch_post_comments(client: EDClient, aweme_id: str) -> list:
    """Cost: 1 unit per call (returns up to 30 comments). Cached."""
    params = {"aweme_id": str(aweme_id)}
    cached = cache.get("tt_post_comments", params)
    if cached is not None:
        return cached
    try:
        res = client.tiktok.post_comments(aweme_id=aweme_id)
        data = res.data
        comments = (
            safe_get(data, "comments", default=None)
            or (data if isinstance(data, list) else [])
        )
        cache.put("tt_post_comments", params, comments)
        return comments
    except Exception as e:
        _check_quota_error(e)
        log.warning(f"TT comments failed for post '{aweme_id}': {e}")
        return []


# ─────────────────────────────────────────────
# PARSERS
# ─────────────────────────────────────────────

def _parse_comment(raw: dict) -> Comment:
    return Comment(
        comment_id=str(safe_get(raw, "cid", default="")),
        author=safe_get(raw, "user", "unique_id", default="")
              or safe_get(raw, "user", "nickname", default=""),
        text=safe_get(raw, "text", default=""),
        likes=safe_get(raw, "digg_count", default=0),
        date=timestamp_to_iso(safe_get(raw, "create_time", default=0)),
    )


def _parse_post(raw: dict) -> Post | None:
    """Parse post fields. Comment fetching happens separately."""
    post_id = str(
        safe_get(raw, "id", default="")
        or safe_get(raw, "aweme_id", default="")
    )
    if not post_id:
        return None

    stats = safe_get(raw, "stats", default={}) or safe_get(raw, "statistics", default={})
    desc = safe_get(raw, "desc", default="")

    likes = safe_get(stats, "diggCount", default=0) or safe_get(stats, "digg_count", default=0)
    comments_count = safe_get(stats, "commentCount", default=0) or safe_get(stats, "comment_count", default=0)
    shares = safe_get(stats, "shareCount", default=0) or safe_get(stats, "share_count", default=0)
    views = safe_get(stats, "playCount", default=0) or safe_get(stats, "play_count", default=0)

    hashtags = extract_hashtags(desc)
    text_extra = safe_get(raw, "textExtra", default=[]) or safe_get(raw, "text_extra", default=[])
    for te in text_extra:
        ht = safe_get(te, "hashtagName", default="")
        if ht and ht not in hashtags:
            hashtags.append(ht)

    # Sponsored detection — TT sources, any of which flips the bit:
    #   1. is_ads (TikTok promoted post)
    #   2. commerce_info.branded_content_type != 0 (creator declared branded content)
    #   3. branded_content_accounts has entries
    #   4. caption carries a recognised sponsorship hashtag
    is_sponsored = bool(
        safe_get(raw, "is_ads", default=False)
        or safe_get(raw, "commerce_info", "branded_content_type", default=0)
        or safe_get(raw, "branded_content_accounts", default=None)
        or has_sponsored_hashtag(desc)
    )

    return Post(
        post_id=post_id,
        text=desc,
        media_type="video",
        likes=likes,
        comments_count=comments_count,
        shares=shares,
        views=views,
        date=timestamp_to_iso(
            safe_get(raw, "createTime", default=0) or safe_get(raw, "create_time", default=0)
        ),
        comments=[],
        hashtags=hashtags,
        is_sponsored=is_sponsored,
    )


def _extract_structured_mentions(raw: dict) -> list[str]:
    """Pull @-handles from TT structured fields (cleaner than caption regex):
       - text_extra entries with type==1 (user mention) → user_id + sec_uid + username
       - branded_content_accounts → declared paid-partnership sponsors
    Returns lowercased handles, ordered, deduped.
    """
    out: list[str] = []

    def _push(handle: str | None) -> None:
        if not handle:
            return
        h = str(handle).lower().lstrip("@").rstrip(".")
        if h and h not in out:
            out.append(h)

    text_extra = safe_get(raw, "textExtra", default=[]) or safe_get(raw, "text_extra", default=[])
    for te in text_extra or []:
        # type==1 marks user-mention entries; hashtags are type==0
        if safe_get(te, "type", default=0) == 1:
            _push(
                safe_get(te, "user_unique_id", default="")
                or safe_get(te, "username", default="")
                or safe_get(te, "user", "unique_id", default="")
            )
    for bc in safe_get(raw, "branded_content_accounts", default=[]) or []:
        _push(safe_get(bc, "username", default="") or safe_get(bc, "unique_id", default=""))
    return out


def _attach_comments(client: EDClient, posts: list[Post], max_per_post: int) -> None:
    """In-place: fetch comments for each post. Cost: 1u per post."""
    for post in posts:
        if not post.post_id or post.comments_count <= 0:
            continue
        try:
            raw_comments = _fetch_post_comments(client, post.post_id)
        except QuotaExhaustedError:
            raise
        except Exception:
            raw_comments = []
        post.comments = [_parse_comment(c) for c in raw_comments[:max_per_post]]


# ─────────────────────────────────────────────
# MAIN COLLECTOR
# ─────────────────────────────────────────────

def collect_tiktok(
    username: str,
    fetch_comments: bool = True,
    depth: int = 1,
    max_posts: int = DEFAULT_POST_COUNT,
) -> InfluencerProfile | None:
    """
    Full TikTok collection pipeline.

    Args:
        username: handle without @
        fetch_comments: if False, skip per-post comment calls (saves 1u × #posts).
                        Pass False from brand enrichment.
        depth: pagination depth (10 posts per depth).
        max_posts: hard limit on posts kept.
    """
    log.info(
        f"Collecting TikTok data for @{username} "
        f"(comments={fetch_comments}, depth={depth})..."
    )
    if not API_TOKEN:
        log.error("ENSEMBLEDATA_API_TOKEN unset — cannot call TikTok API")
        return None

    client = EDClient(API_TOKEN)

    user_data = _fetch_user_info(client, username)
    if not user_data:
        return None

    stats = safe_get(user_data, "stats", default={})
    user = safe_get(user_data, "user", default={})

    profile = InfluencerProfile(
        username=username,
        platform="tiktok",
        full_name=safe_get(user, "nickname", default=""),
        bio=safe_get(user, "signature", default=""),
        followers=safe_get(stats, "followerCount", default=0),
        following=safe_get(stats, "followingCount", default=0),
        total_posts=safe_get(stats, "videoCount", default=0),
        country=safe_get(user, "region", default=""),
    )

    raw_posts = _fetch_user_posts(client, username, depth=depth)[:max_posts]

    parsed: list[Post] = []
    total_likes = 0
    total_comments = 0
    total_views = 0
    all_mentions: list[str] = []

    for raw in raw_posts:
        post = _parse_post(raw)
        if not post:
            continue
        # TT canonical post URL: /@<handle>/video/<aweme_id>. _parse_post
        # doesn't have the username, so we build it here.
        if post.post_id:
            post.post_url = f"https://www.tiktok.com/@{username}/video/{post.post_id}"
        parsed.append(post)
        total_likes += post.likes
        total_comments += post.comments_count
        total_views += post.views
        # Caption-regex mentions ∪ TT structured mentions/branded-content handles.
        all_mentions.extend(extract_mentions(post.text))
        all_mentions.extend(_extract_structured_mentions(raw))

    if fetch_comments and parsed:
        _attach_comments(client, parsed, DEFAULT_COMMENT_COUNT)

    profile.posts = parsed
    n = len(parsed)
    if n > 0:
        profile.avg_likes = round(total_likes / n, 2)
        profile.avg_comments = round(total_comments / n, 2)
        rate, basis, observed = compute_engagement_rate_v2(parsed, profile.followers)
        profile.engagement_rate = rate
        profile.engagement_rate_basis = basis
        profile.engagement_observed_posts = observed

    seen: list[str] = []
    for m in all_mentions:
        if m not in seen:
            seen.append(m)
    profile.brand_collaborations = seen
    profile.sponsored_posts_count = sum(1 for p in parsed if p.is_sponsored)

    # ── Per-post language tagging (helps Engine 2 routing) ──
    for post in parsed:
        post.language = detect_language(post.text)

    # ── Heuristic enrichment for fields EnsembleData doesn't expose ──
    all_hashtags: list[str] = [h for post in parsed for h in post.hashtags]
    captions: list[str] = [post.text for post in parsed if post.text]
    all_comments_text: list[str] = [
        c.text for post in parsed for c in post.comments if c.text
    ]
    all_comments_objs: list[Comment] = [c for post in parsed for c in post.comments]

    profile.niche = infer_niche(
        profile.bio,
        all_hashtags,
        captions=captions,
        brand_collaborations=profile.brand_collaborations,
    )

    # TikTok's user.region (already in profile.country) is the strongest country
    # signal — only fall back to inference if the API didn't provide one.
    if not profile.country:
        profile.country, profile.city = infer_location(
            profile.bio, all_hashtags, captions, mentions=all_mentions
        )
    else:
        _, profile.city = infer_location(
            profile.bio, all_hashtags, captions, mentions=all_mentions
        )

    audience = infer_audience(all_hashtags, ["tiktok"], industry=profile.niche)
    if audience.get("no_signal"):
        profile.audience_age_split = {}
        profile.audience_gender_split = {}
    else:
        profile.audience_age_split = split_age_range_to_buckets(
            audience["age"], audience["confidence"]
        )
        profile.audience_gender_split = derive_audience_gender_split(
            audience["gender"], audience["confidence"], comments=all_comments_objs,
        )
    profile.audience_top_countries = infer_audience_countries(
        bio=profile.bio,
        captions=captions,
        hashtags=all_hashtags,
        comments_text=all_comments_text,
        primary_country=profile.country,
    )

    profile.fake_followers_ratio = infer_fake_follower_ratio(
        followers=profile.followers,
        following=profile.following,
        engagement_rate=profile.engagement_rate,
        comments=all_comments_objs,
        bio=profile.bio,
        engagement_rate_basis=profile.engagement_rate_basis,
    )
    profile.follower_growth_rate = infer_growth_rate_proxy(parsed)

    log.info(
        f"Done: @{username} — {profile.followers} followers, "
        f"{n} posts, {total_views} total views, engagement={profile.engagement_rate}%, "
        f"niche={profile.niche or '?'}, country={profile.country or '?'}, "
        f"fake≈{profile.fake_followers_ratio}, mentions={len(seen)}"
    )
    return profile
