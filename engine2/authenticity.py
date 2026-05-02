"""Authenticity heuristics — 5 rules with missing-data tolerance.

Each rule returns (suspicious: bool, reason: str | None).
Rules that require unavailable data are gracefully skipped; the report
records which rules were applied vs skipped for transparency.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import Comment, Post, InfluencerProfile, AuthenticityReport


# ── Rule implementations ───────────────────────────────────────────────────────

_EMOJI_RE = re.compile(
    "[\U0001F600-\U0001F64F"
    "\U0001F300-\U0001F5FF"
    "\U0001F680-\U0001F6FF"
    "\U0001F1E0-\U0001F1FF"
    "\U00002700-\U000027BF"
    "\U0001F900-\U0001F9FF"
    "\u2600-\u26FF\u2700-\u27BF]+",
    flags=re.UNICODE,
)
_BOT_HANDLE_RE = re.compile(r"^[a-z]+\d{4,}$|^user_\d+$", re.IGNORECASE)
_BURST_WINDOW_SECONDS = 60
_BURST_MIN_COMMENTS = 5


def _is_emoji_only(text: str) -> bool:
    stripped = _EMOJI_RE.sub("", text).strip()
    return len(stripped) == 0


def rule_length_anomaly(comment: Comment) -> tuple[bool, str | None]:
    """Flag empty texts and emoji-only comments."""
    text = comment.text.strip()
    if len(text) < 5:
        return True, "length_anomaly:too_short"
    if _is_emoji_only(text):
        return True, "length_anomaly:emoji_only"
    return False, None


def rule_duplication(
    comment: Comment, global_text_author_map: dict[str, set[str]]
) -> tuple[bool, str | None]:
    """Flag verbatim text that appears from >= 2 different authors across the profile."""
    authors = global_text_author_map.get(comment.text.strip(), set())
    if len(authors) >= 2:
        return True, "duplication:verbatim_multi_author"
    return False, None


def rule_burst(
    comment: Comment,
    author_timestamps: dict[str, list[datetime]],
    timestamps_missing: bool,
) -> tuple[bool, str | None]:
    """Flag same-author burst: >= 5 comments within a 60-second window."""
    if timestamps_missing:
        return False, None  # graceful skip handled at profile level
    timestamps = author_timestamps.get(comment.author, [])
    if len(timestamps) < _BURST_MIN_COMMENTS:
        return False, None
    sorted_ts = sorted(timestamps)
    for i in range(len(sorted_ts) - _BURST_MIN_COMMENTS + 1):
        window = sorted_ts[i : i + _BURST_MIN_COMMENTS]
        delta = (window[-1] - window[0]).total_seconds()
        if delta <= _BURST_WINDOW_SECONDS:
            return True, f"burst:{comment.author}:{_BURST_MIN_COMMENTS}_in_{int(delta)}s"
    return False, None


def rule_bot_handle(comment: Comment) -> tuple[bool, str | None]:
    """Flag authors matching bot-like handle patterns."""
    if _BOT_HANDLE_RE.match(comment.author):
        return True, f"bot_handle:{comment.author}"
    return False, None


def rule_zero_engagement_duplicate(
    comment: Comment, global_text_count: dict[str, int]
) -> tuple[bool, str | None]:
    """Flag duplicated text with zero likes — likely spam injection."""
    if comment.likes == 0 and global_text_count.get(comment.text.strip(), 0) >= 2:
        return True, "zero_engagement_duplicate"
    return False, None


# ── Profile-level aggregation ──────────────────────────────────────────────────

def _build_lookup_tables(
    posts: list[Post],
) -> tuple[dict[str, set[str]], dict[str, int], dict[str, list[datetime]], bool]:
    """Pre-compute cross-post lookup tables needed by multi-comment rules.

    Returns:
        text_author_map: text → set of unique authors
        text_count: text → total occurrence count
        author_timestamps: author → list of parsed datetimes
        timestamps_missing: True if any comment has an empty date
    """
    text_author_map: dict[str, set[str]] = defaultdict(set)
    text_count: dict[str, int] = defaultdict(int)
    author_timestamps: dict[str, list[datetime]] = defaultdict(list)
    timestamps_missing = False

    for post in posts:
        for c in post.comments:
            key = c.text.strip()
            text_author_map[key].add(c.author)
            text_count[key] += 1
            if not c.date:
                timestamps_missing = True
            else:
                try:
                    author_timestamps[c.author].append(datetime.fromisoformat(c.date))
                except ValueError:
                    timestamps_missing = True

    return dict(text_author_map), dict(text_count), dict(author_timestamps), timestamps_missing


def analyze(profile: InfluencerProfile) -> AuthenticityReport:
    """Run all 5 heuristics over every comment in the profile.

    Returns an AuthenticityReport with per-post ratios and aggregate metrics.
    """
    text_author_map, text_count, author_timestamps, timestamps_missing = _build_lookup_tables(
        profile.posts
    )

    rules_applied = ["length_anomaly", "duplication", "bot_handle", "zero_engagement_duplicate"]
    rules_skipped: list[str] = []

    if timestamps_missing:
        rules_skipped.append("burst_pattern_missing_timestamps")
    else:
        rules_applied.append("burst_pattern")

    total_comments = 0
    suspicious_comments = 0
    per_post_ratios: dict[str, float] = {}

    for post in profile.posts:
        post_suspicious = 0
        post_total = len(post.comments)
        total_comments += post_total

        for comment in post.comments:
            flags: list[str] = []

            sus, reason = rule_length_anomaly(comment)
            if sus and reason:
                flags.append(reason)

            sus, reason = rule_duplication(comment, text_author_map)
            if sus and reason:
                flags.append(reason)

            sus, reason = rule_burst(comment, author_timestamps, timestamps_missing)
            if sus and reason:
                flags.append(reason)

            sus, reason = rule_bot_handle(comment)
            if sus and reason:
                flags.append(reason)

            sus, reason = rule_zero_engagement_duplicate(comment, text_count)
            if sus and reason:
                flags.append(reason)

            if flags:
                post_suspicious += 1
                suspicious_comments += 1

        per_post_ratios[post.post_id] = (
            post_suspicious / post_total if post_total > 0 else 0.0
        )

    fake_comment_ratio = suspicious_comments / max(1, total_comments)

    return AuthenticityReport(
        username=profile.username,
        platform=profile.platform,
        fake_comment_ratio=round(fake_comment_ratio, 4),
        suspicious_comment_count=suspicious_comments,
        total_comments=total_comments,
        rules_applied=rules_applied,
        rules_skipped=rules_skipped,
        per_post_ratios=per_post_ratios,
    )
