"""
Engine 1 — Instagram Collector
Scrapes Instagram influencer profiles, posts, and comments via EnsembleData API.

Cost-aware: every API helper checks engine 1/.cache/ before paying units.
Brand enrichment passes fetch_comments=False to skip the expensive comment loop.
"""
import sys, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ensembledata.api import EDClient
from . import cache
from .config import API_TOKEN, DEFAULT_POST_COUNT, DEFAULT_COMMENT_COUNT, DEFAULT_IG_CHUNK_SIZE, log
from .quota import QuotaExhaustedError
from .utils import (
    safe_get, compute_engagement_rate_v2,
    extract_hashtags, timestamp_to_iso, extract_mentions,
    infer_niche, infer_location, infer_audience, infer_audience_countries,
    infer_fake_follower_ratio, infer_growth_rate_proxy,
    split_age_range_to_buckets, derive_audience_gender_split, detect_language,
    has_sponsored_hashtag,
)
from models import InfluencerProfile, Post, Comment


# ─────────────────────────────────────────────
# ERROR HANDLING
# ─────────────────────────────────────────────

def _check_quota_error(exc: Exception) -> None:
    """Raise QuotaExhaustedError if the API returned 495."""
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
    """Cost: 3 units. Cached."""
    params = {"username": username}
    cached = cache.get("ig_user_info", params)
    if cached is not None:
        log.info(f"[cache] IG user_info @{username}")
        return cached
    try:
        res = client.instagram.user_info(username=username)
        cache.put("ig_user_info", params, res.data)
        return res.data
    except Exception as e:
        _check_quota_error(e)
        log.error(f"IG user_info failed for '{username}': {e}")
        return None


def _fetch_basic_info(client: EDClient, user_id: int) -> dict | None:
    """Cost: 4 units. Cached. Returns {id, username, followers, following}."""
    params = {"user_id": int(user_id)}
    cached = cache.get("ig_basic_info", params)
    if cached is not None:
        log.info(f"[cache] IG basic_info user_id={user_id}")
        return cached
    try:
        import requests as _req
        r = _req.get(
            "https://ensembledata.com/apis/instagram/user/basic-info",
            params={"user_id": int(user_id), "token": API_TOKEN},
            timeout=15,
        )
        log.info(f"HTTP Request: GET {r.url} \"{r.status_code}\"")
        r.raise_for_status()
        data = r.json().get("data", r.json())
        cache.put("ig_basic_info", params, data)
        return data
    except Exception as e:
        _check_quota_error(e)
        log.warning(f"IG basic_info failed for user_id={user_id}: {e}")
        return None


def _fetch_user_posts(
    client: EDClient,
    username: str,
    user_id: int | None = None,
    chunk_size: int = DEFAULT_IG_CHUNK_SIZE,
) -> tuple[list, int]:
    """Cost: ~chunk_size units (1 per returned post). Cached.
    Returns (list_of_posts, total_post_count).
    """
    resolved_user_id = user_id
    if resolved_user_id is None:
        user_data = _fetch_user_info(client, username) or {}
        resolved_user_id = (
            safe_get(user_data, "id", default=None)
            or safe_get(user_data, "pk", default=None)
        )
    if resolved_user_id is None:
        log.error(f"IG user_posts failed for '{username}': missing user_id")
        return [], 0

    params = {"user_id": int(resolved_user_id), "depth": 1, "chunk_size": chunk_size}
    cached = cache.get("ig_user_posts_v2", params)
    if cached is not None:
        log.info(f"[cache] IG user_posts @{username} (chunk_size={chunk_size})")
        edges = cached.get("edges", [])
        count = cached.get("count", 0)
        return edges, count

    try:
        res = client.instagram.user_posts(
            user_id=int(resolved_user_id),
            depth=1,
            chunk_size=chunk_size,
        )
        data = res.data
        total_count = safe_get(data, "count", default=0)
        edges = (
            safe_get(data, "edges", default=None)
            or safe_get(data, "posts", default=None)
            or safe_get(data, "data", default=None)
            or (data if isinstance(data, list) else [])
        )
        cache.put("ig_user_posts_v2", params, {"edges": edges, "count": total_count})
        return edges, total_count
    except Exception as e:
        _check_quota_error(e)
        log.error(f"IG user_posts failed for '{username}': {e}")
        return [], 0


def _fetch_post_comments(client: EDClient, media_id: int) -> list:
    """Cost: 2 units per call (popular sort returns ~15 comments). Cached."""
    params = {"media_id": int(media_id), "sorting": "popular"}
    cached = cache.get("ig_post_comments", params)
    if cached is not None:
        return cached
    try:
        res = client.instagram.post_comments(
            media_id=media_id,
            cursor="",
            sorting="popular",
        )
        data = res.data
        comments = (
            safe_get(data, "data", default=None)
            or safe_get(data, "comments", default=None)
            or (data if isinstance(data, list) else [])
        )
        cache.put("ig_post_comments", params, comments)
        return comments
    except Exception as e:
        _check_quota_error(e)
        log.warning(f"IG comments failed for post '{media_id}': {e}")
        return []


# ─────────────────────────────────────────────
# PARSERS — turn raw dicts into model objects
# ─────────────────────────────────────────────

def _parse_comment(raw: dict) -> Comment:
    node = safe_get(raw, "node", default=raw)
    return Comment(
        # IG GraphQL returns the comment id under `pk` (string). `id` is sometimes
        # absent or holds the user id — always prefer `pk` first.
        comment_id=str(safe_get(node, "pk", default="") or safe_get(node, "id", default="")),
        author=safe_get(node, "owner", "username", default="")
              or safe_get(node, "user", "username", default=""),
        text=safe_get(node, "text", default=""),
        likes=safe_get(node, "edge_liked_by", "count", default=0)
             or safe_get(node, "like_count", default=0),
        date=timestamp_to_iso(safe_get(node, "created_at", default=0)),
    )


def _parse_post(raw: dict) -> Post | None:
    """Parse post fields. Comment fetching happens separately (see attach_comments)."""
    node = safe_get(raw, "node", default=raw)
    post_id = str(safe_get(node, "id", default=""))
    if not post_id:
        return None

    caption_edges = safe_get(node, "edge_media_to_caption", "edges", default=[])
    text = safe_get(caption_edges, 0, "node", "text", default="") if caption_edges else ""
    if not text:
        text = safe_get(node, "caption", "text", default="")

    raw_likes = (
        safe_get(node, "edge_media_preview_like", "count", default=0)
        or safe_get(node, "like_count", default=0)
    )
    likes = max(0, raw_likes)  # IG returns -1 when creator hides like count
    comments_count = (
        safe_get(node, "edge_media_to_comment", "count", default=0)
        or safe_get(node, "comment_count", default=0)
    )
    views = safe_get(node, "video_view_count", default=0)

    if safe_get(node, "is_video", default=False):
        media_type = "video"
    elif safe_get(node, "__typename", default="") == "GraphSidecar":
        media_type = "carousel"
    else:
        media_type = "image"

    # Sponsored detection — three sources, any of them flips the bit:
    #   1. IG's own paid_partnership flag (creator declared sponsorship in-app)
    #   2. edge_media_to_sponsor_user has at least one entry (paid partnership tag)
    #   3. caption carries a recognised sponsorship hashtag (#ad / #sponsored / etc.)
    is_sponsored = bool(
        safe_get(node, "is_paid_partnership", default=False)
        or safe_get(node, "edge_media_to_sponsor_user", "edges", default=[])
        or has_sponsored_hashtag(text)
    )

    # Shortcode is the human-readable post slug (e.g. "Cabc123XYZ"); `id` is
    # the numeric pk we use for the comments API. Build a deep-link URL when
    # we have a shortcode — admin posts card uses it for click-through.
    shortcode = safe_get(node, "shortcode", default="") or safe_get(node, "code", default="")
    post_url = f"https://www.instagram.com/p/{shortcode}/" if shortcode else ""

    return Post(
        post_id=post_id,
        text=text,
        media_type=media_type,
        likes=likes,
        comments_count=comments_count,
        shares=0,
        views=views,
        date=timestamp_to_iso(safe_get(node, "taken_at_timestamp", default=0)),
        comments=[],
        hashtags=extract_hashtags(text),
        is_sponsored=is_sponsored,
        post_url=post_url,
    )


def _extract_structured_mentions(raw: dict) -> list[str]:
    """Pull @-handles from IG's structured fields (cleaner than caption regex):
       - edge_media_to_tagged_user  → in-photo tagged accounts
       - edge_media_to_sponsor_user → declared paid-partnership sponsors
       - coauthor_producers         → IG co-authors
    Returns lowercased handles, ordered, deduped.
    """
    node = safe_get(raw, "node", default=raw)
    out: list[str] = []

    def _push(handle: str | None) -> None:
        if not handle:
            return
        h = str(handle).lower().lstrip("@").rstrip(".")
        if h and h not in out:
            out.append(h)

    for edge in safe_get(node, "edge_media_to_tagged_user", "edges", default=[]) or []:
        _push(safe_get(edge, "node", "user", "username", default=""))
    for edge in safe_get(node, "edge_media_to_sponsor_user", "edges", default=[]) or []:
        # Sponsor-user edges expose the sponsor handle under .sponsor.username
        _push(
            safe_get(edge, "node", "sponsor", "username", default="")
            or safe_get(edge, "node", "user", "username", default="")
        )
    for ca in safe_get(node, "coauthor_producers", default=[]) or []:
        _push(safe_get(ca, "username", default=""))
    return out


def _attach_comments(client: EDClient, posts: list[Post], max_per_post: int) -> None:
    """In-place: fetch comments for each post that has any. Cost: 2u per post."""
    for post in posts:
        if not post.post_id or post.comments_count <= 0:
            continue
        try:
            raw_comments = _fetch_post_comments(client, int(post.post_id))
        except QuotaExhaustedError:
            raise
        except Exception:
            raw_comments = []
        post.comments = [_parse_comment(c) for c in raw_comments[:max_per_post]]


# ─────────────────────────────────────────────
# MAIN COLLECTOR
# ─────────────────────────────────────────────

def collect_instagram(
    username: str,
    fetch_comments: bool = True,
    chunk_size: int = DEFAULT_IG_CHUNK_SIZE,
    max_posts: int = DEFAULT_POST_COUNT,
) -> InfluencerProfile | None:
    """
    Full Instagram collection pipeline.

    Args:
        username: handle without @
        fetch_comments: if False, skip per-post comment calls (saves 2u × #posts).
                        Pass False from brand enrichment, True for influencer scoring.
        chunk_size: how many posts to fetch (1u each). Default 10.
        max_posts: hard limit on posts kept. Default 12.
    """
    log.info(
        f"Collecting Instagram data for @{username} "
        f"(comments={fetch_comments}, chunk_size={chunk_size})..."
    )
    if not API_TOKEN:
        log.error("ENSEMBLEDATA_API_TOKEN unset — cannot call Instagram API")
        return None

    client = EDClient(API_TOKEN)

    user_data = _fetch_user_info(client, username)
    if not user_data:
        return None

    user_id = safe_get(user_data, "id", default=None) or safe_get(user_data, "pk", default=None)

    # user/info (3u) has name/pk but NO follower counts.
    # user/basic-info (4u) has followers/following.
    basic = _fetch_basic_info(client, int(user_id)) if user_id else None

    profile = InfluencerProfile(
        username=username,
        platform="instagram",
        full_name=safe_get(user_data, "full_name", default=""),
        bio=safe_get(user_data, "biography", default=""),
        followers=safe_get(basic, "followers", default=0) if basic else 0,
        following=safe_get(basic, "following", default=0) if basic else 0,
    )

    raw_posts, total_count = _fetch_user_posts(
        client, username, user_id=user_id, chunk_size=chunk_size,
    )
    raw_posts = raw_posts[:max_posts]
    profile.total_posts = total_count or len(raw_posts)

    parsed: list[Post] = []
    visible_likes: list[int] = []   # only posts where likes aren't hidden
    total_comments = 0
    all_mentions: list[str] = []

    for raw in raw_posts:
        post = _parse_post(raw)
        if not post:
            continue
        parsed.append(post)
        if post.likes > 0:  # only count posts with visible likes
            visible_likes.append(post.likes)
        total_comments += post.comments_count
        # Caption-regex mentions ∪ IG structured tagged/sponsor/coauthor handles.
        all_mentions.extend(extract_mentions(post.text))
        all_mentions.extend(_extract_structured_mentions(raw))

    if fetch_comments and parsed:
        _attach_comments(client, parsed, DEFAULT_COMMENT_COUNT)

    profile.posts = parsed
    n = len(parsed)
    if n > 0:
        # avg_likes uses only posts with visible likes
        if visible_likes:
            profile.avg_likes = round(sum(visible_likes) / len(visible_likes), 2)
        profile.avg_comments = round(total_comments / n, 2)
        # Per-post averaged ER, views-aware, missing-likes aware.
        rate, basis, observed = compute_engagement_rate_v2(parsed, profile.followers)
        profile.engagement_rate = rate
        profile.engagement_rate_basis = basis
        profile.engagement_observed_posts = observed

    # Deduped @mentions become brand_collaborations (lowercase, ordered)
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
    profile.country, profile.city = infer_location(
        profile.bio, all_hashtags, captions, mentions=all_mentions
    )

    audience = infer_audience(all_hashtags, ["instagram"], industry=profile.niche)
    if audience.get("no_signal"):
        # No hashtag votes, no industry override — admit "we don't know"
        # rather than emit a soft uniform-ish split that engine 4 would
        # cosine-match on noise.
        profile.audience_age_split = {}
        profile.audience_gender_split = {}
    else:
        profile.audience_age_split = split_age_range_to_buckets(
            audience["age"], audience["confidence"]
        )
        # Gender: blend hashtag signal with audience-side comment-author names.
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
        f"{n} posts, engagement={profile.engagement_rate}%, "
        f"niche={profile.niche or '?'}, country={profile.country or '?'}, "
        f"fake≈{profile.fake_followers_ratio}, mentions={len(seen)}"
    )
    return profile
