"""SentimentClient Protocol — uniform interface for all model backends.

Every Tier-1 BERT and the Tier-2 Atlas-Chat client implements this protocol so
the router can swap models behind a language with a one-line change.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from models import SentimentResult


@runtime_checkable
class SentimentClient(Protocol):
    """Predicts sentiment for a text. All concrete clients implement this."""

    model_id: str

    def predict(
        self,
        text: str,
        text_id: str,
        text_kind: str = "post",
        parent_post_id: str = "",
        language_detected: str = "",
    ) -> SentimentResult:
        """Single-text prediction."""
        ...

    def predict_batch(
        self,
        items: list[tuple[str, str]],
        text_kind: str = "post",
        language_detected: str = "",
    ) -> list[SentimentResult]:
        """Batched prediction. `items` is a list of (text, text_id)."""
        ...
