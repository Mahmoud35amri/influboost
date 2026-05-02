"""CAMeLBERT-DA sentiment client — default Arabic-script classifier.

Model: CAMeL-Lab/bert-base-arabic-camelbert-da-sentiment
Covers: Dialectal Arabic (Egyptian, Levantine, Maghrebi mix via ASTD+ArSAS+SemEval).
Used for: arabic, darija_ar, french, english, mixed routes.
"""
from __future__ import annotations

import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from models import SentimentResult

MODEL_ID = "CAMeL-Lab/bert-base-arabic-camelbert-da-sentiment"

_LABEL_MAP = {
    "positive": ("positive", 1.0),
    "negative": ("negative", -1.0),
    "neutral":  ("neutral",  0.0),
    # The model may return uppercase or abbreviated labels — normalise below
    "pos": ("positive", 1.0),
    "neg": ("negative", -1.0),
    "neu": ("neutral",  0.0),
    "label_0": ("negative", -1.0),
    "label_1": ("neutral",  0.0),
    "label_2": ("positive", 1.0),
}

_MAX_TOKENS = 512


def _normalise(raw_label: str, score: float) -> tuple[str, float, float]:
    """Return (sentiment_label, sentiment_score, confidence)."""
    key = raw_label.lower().strip()
    label, direction = _LABEL_MAP.get(key, ("neutral", 0.0))
    return label, direction * score, score


class CAMeLBERTDAClient:
    model_id: str = MODEL_ID

    def __init__(self) -> None:
        from transformers import pipeline, AutoTokenizer
        self._tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
        import torch
        _device = 0 if torch.cuda.is_available() else -1
        self._pipe = pipeline(
            "text-classification",
            model=MODEL_ID,
            tokenizer=self._tokenizer,
            truncation=True,
            max_length=_MAX_TOKENS,
            device=_device,
        )

    def _truncate(self, text: str) -> str:
        tokens = self._tokenizer.encode(text, add_special_tokens=False)
        if len(tokens) <= _MAX_TOKENS - 2:
            return text
        trimmed = self._tokenizer.decode(tokens[: _MAX_TOKENS - 2], skip_special_tokens=True)
        return trimmed

    def predict(
        self,
        text: str,
        text_id: str,
        text_kind: str = "post",
        parent_post_id: str = "",
        language_detected: str = "",
    ) -> SentimentResult:
        result = self._pipe(self._truncate(text))[0]
        label, score, conf = _normalise(result["label"], result["score"])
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
        texts = [self._truncate(t) for t, _ in items]
        raw = self._pipe(texts, batch_size=32)
        results = []
        for (text, text_id), r in zip(items, raw):
            label, score, conf = _normalise(r["label"], r["score"])
            results.append(SentimentResult(
                text_id=text_id,
                text_snippet=text[:100],
                sentiment_score=score,
                sentiment_label=label,
                text_kind=text_kind,
                confidence=conf,
                language_detected=language_detected,
            ))
        return results
