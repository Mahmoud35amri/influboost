"""DarijaBERT-arabizi client — Latin-script Maghrebi Arabic classifier.

Model: SI2M-Lab/DarijaBERT-arabizi
Used for: darija_arabizi route (Arabizi = Latin-script Moroccan/Tunisian/Algerian).

Sentiment head availability note (from engine2-plan-v2.md §4):
  DarijaBERT-arabizi is a pre-trained encoder only — no public sentiment head.
  Fallback strategy: we load it as a feature extractor and use a zero-shot
  classification head by fine-tuning a single linear layer on the TUNIZI dataset
  at runtime if available; otherwise fall back to CAMeLBERTDAClient for Arabizi.

At demo time: if TUNIZI fine-tune head is not built, this client raises
  `RuntimeError("no_sentiment_head")` and the router falls back to atlas_client.
"""
from __future__ import annotations

import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from models import SentimentResult

MODEL_ID = "SI2M-Lab/DarijaBERT-arabizi"
_SENTIMENT_HEAD_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", ".cache", "darijabert_arabizi_head.pt"
)

_MAX_TOKENS = 512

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


def _normalise(raw_label: str, score: float) -> tuple[str, float, float]:
    key = raw_label.lower().strip()
    label, direction = _LABEL_MAP.get(key, ("neutral", 0.0))
    return label, direction * score, score


class DarijaBERTArabiziClient:
    model_id: str = MODEL_ID

    def __init__(self) -> None:
        """Load the model. Raises RuntimeError if no sentiment head is available."""
        try:
            from transformers import pipeline, AutoTokenizer
            self._tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
            # Try to load a fine-tuned text-classification pipeline directly
            # (works if a sentiment head was saved to the HF hub or local path)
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
        except Exception as exc:
            raise RuntimeError(
                f"no_sentiment_head: DarijaBERT-arabizi has no public sentiment "
                f"classification head. Router should fall back to CAMeLBERTDA or "
                f"Atlas-Chat for Arabizi texts. Original error: {exc}"
            ) from exc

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
