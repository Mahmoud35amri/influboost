"""arabic-MARBERT-sentiment client — MSA-leaning Arabic backup classifier.

Model: Ammar-alhaj-ali/arabic-MARBERT-sentiment
Used for: arabic route when text exhibits strong MSA features (backup / fallback).
Trained on: KAUST Arabic sentiment dataset — good on MSA, limited on dialect.
"""
from __future__ import annotations

import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from models import SentimentResult

MODEL_ID = "Ammar-alhaj-ali/arabic-MARBERT-sentiment"

_LABEL_MAP = {
    "positive": ("positive", 1.0),
    "negative": ("negative", -1.0),
    "neutral":  ("neutral",  0.0),
    "pos":      ("positive", 1.0),
    "neg":      ("negative", -1.0),
    "neu":      ("neutral",  0.0),
    "label_0":  ("negative", -1.0),
    "label_1":  ("neutral",  0.0),
    "label_2":  ("positive", 1.0),
}

_MAX_TOKENS = 512


def _normalise(raw_label: str, score: float) -> tuple[str, float, float]:
    key = raw_label.lower().strip()
    label, direction = _LABEL_MAP.get(key, ("neutral", 0.0))
    return label, direction * score, score


class MARBERTSentimentClient:
    model_id: str = MODEL_ID

    def __init__(self) -> None:
        from transformers import pipeline, AutoTokenizer
        self._tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
        # Force CPU — MARBERT is small (~500 MB) and fast enough on CPU.
        # This keeps the full GPU VRAM free for Atlas-Chat-2B (Tier-2).
        self._pipe = pipeline(
            "text-classification",
            model=MODEL_ID,
            tokenizer=self._tokenizer,
            truncation=True,
            max_length=_MAX_TOKENS,
            device=-1,  # CPU
        )

    def _truncate(self, text: str) -> str:
        tokens = self._tokenizer.encode(text, add_special_tokens=False)
        if len(tokens) <= _MAX_TOKENS - 2:
            return text
        return self._tokenizer.decode(tokens[: _MAX_TOKENS - 2], skip_special_tokens=True)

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
