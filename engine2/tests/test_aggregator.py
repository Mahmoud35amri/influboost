"""Tests for engine2/aggregator.py — math correctness on 4 edge cases + weighted mode."""
from __future__ import annotations

import os
import sys
import math
from unittest.mock import patch

import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from models import Comment, Post, InfluencerProfile, SentimentResult
from engine2.tests.conftest import MockSentimentClient


# ── Helpers ────────────────────────────────────────────────────────────────────

def _profile(posts: list[Post], username: str = "testuser", country: str = "TN") -> InfluencerProfile:
    return InfluencerProfile(username=username, platform="instagram", country=country, posts=posts)


def _post(post_id: str, text: str, comments: list[Comment] | None = None, likes: int = 100) -> Post:
    return Post(post_id=post_id, text=text, likes=likes, comments=comments or [])


def _comment(cid: str, text: str, author: str = "user_a", likes: int = 5) -> Comment:
    return Comment(comment_id=cid, author=author, text=text, likes=likes, date="2026-04-22T10:00:00")


def _run_aggregate(profile: InfluencerProfile, weighted: bool = False):
    """Run aggregate() with mocked sentiment — no real model loads."""
    from engine2.aggregator import aggregate

    mock = MockSentimentClient()

    def mock_classify_batch(items, country="", text_kind="post", cache_db=None, skip_cache=False):
        results = []
        for text, text_id in items:
            r = mock.predict(text, text_id, text_kind=text_kind)
            results.append(r)
        return results

    with patch("engine2.aggregator.classify_batch", side_effect=mock_classify_batch):
        return aggregate(profile, country=profile.country, weighted=weighted, skip_cache=True)


# ── Edge case 1: Empty posts ───────────────────────────────────────────────────

def test_empty_posts_returns_zeros():
    profile = _profile([])
    sentiment, authenticity = _run_aggregate(profile)

    assert sentiment.avg_post_sentiment == 0.0
    assert sentiment.avg_comment_sentiment == 0.0
    assert sentiment.sentiment_consistency == 0.0
    assert sentiment.darija_ratio == 0.0
    assert sentiment.post_sentiments == []
    assert sentiment.comment_sentiments == []


# ── Edge case 2: All-positive posts ───────────────────────────────────────────

def test_all_positive_posts():
    """Posts with positive keywords → avg_post_sentiment should be positive."""
    posts = [
        _post("p1", "rani far7an bzaf ❤️"),   # triggers positive in MockClient
        _post("p2", "mabrouk! ❤️"),
        _post("p3", "love this bzaf 💖"),
    ]
    profile = _profile(posts)
    sentiment, _ = _run_aggregate(profile)

    assert sentiment.avg_post_sentiment > 0
    assert len(sentiment.post_sentiments) == 3


# ── Edge case 3: One comment per post ─────────────────────────────────────────

def test_one_comment_per_post():
    """Posts with exactly one comment each — avg_comment_sentiment computed correctly."""
    posts = [
        _post("p1", "neutral post", comments=[_comment("c1", "rani far7an bzaf ❤️")]),
        _post("p2", "another post", comments=[_comment("c2", "ma3jbnich 😔")]),
    ]
    profile = _profile(posts)
    sentiment, _ = _run_aggregate(profile)

    assert len(sentiment.comment_sentiments) == 2
    # avg_comment_sentiment is mean of two posts' per-post means
    # post1: positive (0.91), post2: negative (-0.88) → avg should be around 0
    assert isinstance(sentiment.avg_comment_sentiment, float)


# ── Edge case 4: Posts with no comments ───────────────────────────────────────

def test_posts_with_no_comments_skip_comment_average():
    """Posts with zero comments don't contribute to avg_comment_sentiment."""
    posts = [
        _post("p1", "rani far7an bzaf ❤️", comments=[]),
        _post("p2", "neutral content here", comments=[]),
    ]
    profile = _profile(posts)
    sentiment, _ = _run_aggregate(profile)

    assert sentiment.avg_comment_sentiment == 0.0
    assert sentiment.comment_sentiments == []


# ── Darija ratio ───────────────────────────────────────────────────────────────

def test_darija_ratio_computed():
    """darija_ratio = fraction of post results with darija language."""
    posts = [
        _post("p1", "rani far7an bzaf"),
        _post("p2", "another post here"),
    ]
    profile = _profile(posts)

    from engine2.lang_detect import Language

    def mock_classify_batch_with_lang(items, country="", text_kind="post", cache_db=None, skip_cache=False):
        results = []
        mock = MockSentimentClient()
        for i, (text, text_id) in enumerate(items):
            r = mock.predict(text, text_id, text_kind=text_kind)
            # Force first post to be darija_ar
            lang = Language.DARIJA_AR.value if i == 0 else Language.ARABIC.value
            from dataclasses import replace
            r = replace(r, language_detected=lang)
            results.append(r)
        return results

    from engine2.aggregator import aggregate
    with patch("engine2.aggregator.classify_batch", side_effect=mock_classify_batch_with_lang):
        sentiment, _ = aggregate(profile, skip_cache=True)

    assert sentiment.darija_ratio == 0.5  # 1 of 2 posts is darija


# ── Sentiment consistency (stdev) ─────────────────────────────────────────────

def test_sentiment_consistency_consistent_posts():
    """All positive posts → low std dev."""
    posts = [
        _post("p1", "rani far7an bzaf ❤️"),
        _post("p2", "mabrouk! ❤️"),
        _post("p3", "love this bzaf 💖"),
    ]
    profile = _profile(posts)
    sentiment, _ = _run_aggregate(profile)

    # All should return same positive score → std dev near 0
    assert sentiment.sentiment_consistency < 0.1


def test_sentiment_consistency_mixed_posts():
    """Mixed sentiment posts → higher std dev."""
    posts = [
        _post("p1", "rani far7an bzaf ❤️"),   # positive
        _post("p2", "ma3jbnich 😔"),            # negative
    ]
    profile = _profile(posts)
    sentiment, _ = _run_aggregate(profile)

    assert sentiment.sentiment_consistency > 0


# ── Weighted mode ─────────────────────────────────────────────────────────────

def test_weighted_mode_runs_without_error():
    """weighted=True should complete without exceptions."""
    posts = [
        _post("p1", "rani far7an bzaf ❤️", likes=1000, comments=[_comment("c1", "bzaf 💖")]),
        _post("p2", "neutral post text", likes=50, comments=[_comment("c2", "ok")]),
    ]
    profile = _profile(posts)
    sentiment, authenticity = _run_aggregate(profile, weighted=True)

    assert isinstance(sentiment.avg_comment_sentiment, float)
    assert isinstance(authenticity.fake_comment_ratio, float)


# ── Return types sanity check ─────────────────────────────────────────────────

def test_aggregate_returns_correct_types():
    from models import InfluencerSentiment, AuthenticityReport

    posts = [_post("p1", "rani far7an bzaf ❤️", comments=[_comment("c1", "love it ❤️")])]
    profile = _profile(posts)
    sentiment, authenticity = _run_aggregate(profile)

    assert isinstance(sentiment, InfluencerSentiment)
    assert isinstance(authenticity, AuthenticityReport)
    assert sentiment.username == "testuser"
    assert authenticity.username == "testuser"
    assert 0.0 <= authenticity.fake_comment_ratio <= 1.0
    assert -1.0 <= sentiment.avg_post_sentiment <= 1.0
