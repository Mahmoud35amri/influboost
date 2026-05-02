"""Smoke tests for cache.py — round-trip a SentimentResult through SQLite."""
from __future__ import annotations

import os

import pytest

from engine2.cache import SentimentCache


@pytest.mark.unit
def test_round_trip_sentiment_result(tmp_path, mock_client) -> None:
    db = tmp_path / "engine2.sqlite"
    cache = SentimentCache(str(db))

    text = "rani far7an bzaf 3lik"
    text_id = "comment_001"
    expected = mock_client.predict(text, text_id)

    assert cache.get(text, mock_client.model_id) is None
    cache.put(text, expected, mock_client.model_id)

    cached = cache.get(text, mock_client.model_id)
    assert cached is not None
    assert cached.sentiment_label == expected.sentiment_label
    assert cached.sentiment_score == pytest.approx(expected.sentiment_score)
    assert cached.text_id == expected.text_id
    assert cache.size() == 1


@pytest.mark.unit
def test_prompt_version_invalidates_cache(tmp_path, mock_client) -> None:
    cache = SentimentCache(str(tmp_path / "engine2.sqlite"))
    text = "ma3jbnich had l'product"
    r = mock_client.predict(text, "x1")
    cache.put(text, r, mock_client.model_id, prompt_version="v1.0")

    assert cache.get(text, mock_client.model_id, prompt_version="v1.0") is not None
    assert cache.get(text, mock_client.model_id, prompt_version="v2.0") is None


@pytest.mark.unit
def test_different_models_have_different_keys(tmp_path, mock_client) -> None:
    cache = SentimentCache(str(tmp_path / "engine2.sqlite"))
    text = "merci beaucoup"
    r = mock_client.predict(text, "x1")
    cache.put(text, r, "modelA")
    assert cache.get(text, "modelA") is not None
    assert cache.get(text, "modelB") is None
