"""Test fixtures for engine2.

Provides a deterministic MockSentimentClient that returns predictable labels
based on simple keyword presence — lets us test router/aggregator/authenticity
logic without loading any real models.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass

import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from models import SentimentResult


_POSITIVE_HINTS = ("far7an", "happy", "love", "❤️", "😍", "🔥", "merci", "zwina", "bnin", "mabrouk", "bzaf 💖", "tbarkellah", "بنين", "زوينة", "فرحان")
_NEGATIVE_HINTS = ("ma3jbnich", "ma3jbtnich", "khasra", "hate", "😔", "😡", "ماشي", "موش", "خاسر")


def _hint_label(text: str) -> tuple[str, float]:
    lowered = text.lower()
    if any(h in lowered or h in text for h in _POSITIVE_HINTS):
        return "positive", 0.91
    if any(h in lowered or h in text for h in _NEGATIVE_HINTS):
        return "negative", 0.88
    return "neutral", 0.65


@dataclass
class MockSentimentClient:
    """Deterministic SentimentClient — labels based on keyword hints."""

    model_id: str = "mock/test-client"
    confidence_override: float | None = None

    def predict(
        self,
        text: str,
        text_id: str,
        text_kind: str = "post",
        parent_post_id: str = "",
        language_detected: str = "",
    ) -> SentimentResult:
        label, conf = _hint_label(text)
        if self.confidence_override is not None:
            conf = self.confidence_override
        score = {"positive": 1.0, "neutral": 0.0, "negative": -1.0}[label] * conf
        return SentimentResult(
            text_id=text_id,
            text_snippet=text[:100],
            sentiment_score=score,
            sentiment_label=label,
            text_kind=text_kind,
            parent_post_id=parent_post_id,
            confidence=conf,
            language_detected=language_detected,
        )

    def predict_batch(
        self,
        items: list[tuple[str, str]],
        text_kind: str = "post",
        language_detected: str = "",
    ) -> list[SentimentResult]:
        return [
            self.predict(t, tid, text_kind=text_kind, language_detected=language_detected)
            for t, tid in items
        ]


@pytest.fixture
def mock_client() -> MockSentimentClient:
    return MockSentimentClient()


@pytest.fixture
def low_confidence_client() -> MockSentimentClient:
    """Client that always returns confidence below any reasonable threshold —
    used to assert the router escalates to Tier-2."""
    return MockSentimentClient(model_id="mock/low-conf", confidence_override=0.40)
