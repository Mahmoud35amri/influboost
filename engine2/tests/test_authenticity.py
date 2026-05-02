"""Tests for engine2/authenticity.py — 5 heuristic rules + profile-level analyze()."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta

import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from models import Comment, Post, InfluencerProfile
from engine2.authenticity import (
    analyze,
    rule_bot_handle,
    rule_burst,
    rule_duplication,
    rule_length_anomaly,
    rule_zero_engagement_duplicate,
)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _comment(text: str, author: str = "user_a", likes: int = 5, date: str = "2026-04-22T10:00:00", cid: str = "c1") -> Comment:
    return Comment(comment_id=cid, author=author, text=text, likes=likes, date=date)


def _profile(posts: list[Post]) -> InfluencerProfile:
    return InfluencerProfile(username="testuser", platform="instagram", posts=posts)


def _post(comments: list[Comment], post_id: str = "p1") -> Post:
    return Post(post_id=post_id, text="some post text", comments=comments)


# ── rule_length_anomaly ────────────────────────────────────────────────────────

def test_length_anomaly_too_short():
    c = _comment("hi")
    fired, reason = rule_length_anomaly(c)
    assert fired is True
    assert reason == "length_anomaly:too_short"


def test_length_anomaly_emoji_only():
    c = _comment("🔥🔥🔥🔥🔥🔥")
    fired, reason = rule_length_anomaly(c)
    assert fired is True
    assert reason == "length_anomaly:emoji_only"


def test_length_anomaly_normal():
    c = _comment("This is a perfectly fine comment!")
    fired, reason = rule_length_anomaly(c)
    assert fired is False
    assert reason is None


def test_length_anomaly_exactly_five_chars():
    c = _comment("hello")
    fired, _ = rule_length_anomaly(c)
    assert fired is False


# ── rule_duplication ───────────────────────────────────────────────────────────

def test_duplication_multi_author():
    text = "follow back"
    text_author_map = {text: {"user_a", "user_b"}}
    c = _comment(text, author="user_a")
    fired, reason = rule_duplication(c, text_author_map)
    assert fired is True
    assert reason == "duplication:verbatim_multi_author"


def test_duplication_single_author():
    text = "nice post!"
    text_author_map = {text: {"user_a"}}
    c = _comment(text, author="user_a")
    fired, reason = rule_duplication(c, text_author_map)
    assert fired is False
    assert reason is None


def test_duplication_text_not_in_map():
    c = _comment("unique text here")
    fired, _ = rule_duplication(c, {})
    assert fired is False


# ── rule_burst ─────────────────────────────────────────────────────────────────

def test_burst_fires():
    base = datetime(2026, 4, 22, 10, 0, 0)
    timestamps = [base + timedelta(seconds=i * 5) for i in range(6)]  # 6 comments in 25s
    c = _comment("spam", author="spammer")
    author_timestamps = {"spammer": timestamps}
    fired, reason = rule_burst(c, author_timestamps, timestamps_missing=False)
    assert fired is True
    assert "burst:spammer" in reason


def test_burst_not_triggered_spread_out():
    base = datetime(2026, 4, 22, 10, 0, 0)
    timestamps = [base + timedelta(seconds=i * 30) for i in range(5)]  # 5 in 120s > 60s window
    c = _comment("comment", author="legit_user")
    author_timestamps = {"legit_user": timestamps}
    fired, _ = rule_burst(c, author_timestamps, timestamps_missing=False)
    assert fired is False


def test_burst_skipped_when_timestamps_missing():
    c = _comment("anything", author="spammer")
    fired, reason = rule_burst(c, {}, timestamps_missing=True)
    assert fired is False
    assert reason is None


def test_burst_too_few_comments():
    base = datetime(2026, 4, 22, 10, 0, 0)
    timestamps = [base + timedelta(seconds=i) for i in range(3)]  # only 3, need >= 5
    c = _comment("comment", author="user_a")
    author_timestamps = {"user_a": timestamps}
    fired, _ = rule_burst(c, author_timestamps, timestamps_missing=False)
    assert fired is False


# ── rule_bot_handle ────────────────────────────────────────────────────────────

def test_bot_handle_fires_user_prefix():
    c = _comment("hi", author="user_1234")
    fired, reason = rule_bot_handle(c)
    assert fired is True
    assert "user_1234" in reason


def test_bot_handle_fires_alpha_digits():
    c = _comment("hi", author="abc9876")
    fired, reason = rule_bot_handle(c)
    assert fired is True


def test_bot_handle_clean_author():
    c = _comment("hi", author="amel_kitchen")
    fired, reason = rule_bot_handle(c)
    assert fired is False
    assert reason is None


def test_bot_handle_short_digits_not_flagged():
    c = _comment("hi", author="abc12")  # only 2 digits after alpha — doesn't match \d{4,}
    fired, _ = rule_bot_handle(c)
    assert fired is False


# ── rule_zero_engagement_duplicate ────────────────────────────────────────────

def test_zero_engagement_duplicate_fires():
    text = "follow back"
    global_text_count = {text: 2}
    c = _comment(text, likes=0)
    fired, reason = rule_zero_engagement_duplicate(c, global_text_count)
    assert fired is True
    assert reason == "zero_engagement_duplicate"


def test_zero_engagement_with_likes():
    text = "follow back"
    global_text_count = {text: 2}
    c = _comment(text, likes=3)
    fired, _ = rule_zero_engagement_duplicate(c, global_text_count)
    assert fired is False


def test_zero_engagement_not_duplicated():
    text = "unique comment"
    global_text_count = {text: 1}
    c = _comment(text, likes=0)
    fired, _ = rule_zero_engagement_duplicate(c, global_text_count)
    assert fired is False


# ── analyze() profile-level ────────────────────────────────────────────────────

def test_analyze_full_profile():
    """Profile with known issues: bot handle, short comment, duplicated zero-engagement text."""
    comments = [
        Comment("c1", "user_1234", "follow back", likes=0, date="2026-04-22T10:00:00"),
        Comment("c2", "real_user", "follow back", likes=0, date="2026-04-22T10:01:00"),
        Comment("c3", "real_user", "Great content, loved it!", likes=5, date="2026-04-22T10:02:00"),
    ]
    post = _post(comments)
    profile = _profile([post])
    report = analyze(profile)

    assert report.username == "testuser"
    assert report.total_comments == 3
    assert report.suspicious_comment_count >= 2  # at least c1 (bot+dup+zero_eng) and c2 (dup+zero_eng)
    assert report.fake_comment_ratio > 0
    assert "length_anomaly" in report.rules_applied
    assert "duplication" in report.rules_applied
    assert "bot_handle" in report.rules_applied
    assert "p1" in report.per_post_ratios


def test_analyze_missing_timestamps_skips_burst():
    """When any comment has empty date, burst rule is skipped."""
    comments = [
        Comment("c1", "user_a", "Normal comment here", likes=2, date=""),  # missing date
        Comment("c2", "user_b", "Another comment here", likes=1, date="2026-04-22T10:00:00"),
    ]
    post = _post(comments)
    profile = _profile([post])
    report = analyze(profile)

    assert "burst_pattern_missing_timestamps" in report.rules_skipped
    assert "burst_pattern" not in report.rules_applied


def test_analyze_empty_profile():
    """Profile with no posts returns all zeroes."""
    profile = _profile([])
    report = analyze(profile)

    assert report.fake_comment_ratio == 0.0
    assert report.suspicious_comment_count == 0
    assert report.total_comments == 0
    assert report.per_post_ratios == {}
    assert report.rules_skipped == []


def test_analyze_clean_comments():
    """Profile with perfectly clean comments returns zero suspicious."""
    comments = [
        Comment("c1", "alice", "I love this recipe, will definitely try it!", likes=10, date="2026-04-22T10:00:00"),
        Comment("c2", "bob99", "Beautiful post, thanks for sharing!", likes=7, date="2026-04-22T10:05:00"),
    ]
    post = _post(comments)
    profile = _profile([post])
    report = analyze(profile)

    assert report.suspicious_comment_count == 0
    assert report.fake_comment_ratio == 0.0
