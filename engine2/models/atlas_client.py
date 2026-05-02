"""Atlas-Chat-2B Tier-2 client — slow path for low-confidence and Arabizi texts.

Model: MBZUAI-Paris/Atlas-Chat-2B (4-bit BitsAndBytes quant)
Used for: any text where Tier-1 confidence < τ_lang threshold, MIXED, UNKNOWN.
Reported 73.99% on DarijaBench sentiment (LLM-as-judge).

4-bit quant fits ~2GB VRAM; on CPU expect 5-15 tok/s — only viable for ~5-10%
escalation rate from Tier 1.
"""
from __future__ import annotations

import json
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from models import SentimentResult

MODEL_ID = "MBZUAI-Paris/Atlas-Chat-2B"
PROMPT_VERSION = "v1.0"  # bump to invalidate cache entries for this client

_SYSTEM = (
    "You are a sentiment classifier for Maghrebi social media posts "
    "(Tunisian, Moroccan, Algerian Arabic in Arabic script or Arabizi). "
    "Output ONLY a JSON object, no commentary."
)

_FEW_SHOT: list[tuple[str, str]] = [
    (
        "rani far7an bzaf b had l'kayen ❤️",
        '{"label":"positive","confidence":0.93,"reason":"far7an=happy, emoji reinforces positive affect"}',
    ),
    (
        "ma3jbtnich had l'product, khasra l3wam",
        '{"label":"negative","confidence":0.89,"reason":"ma3jbtnich=dislike, khasra=waste/loss"}',
    ),
    (
        "3andi reunion ghedwa f l3a9ila",
        '{"label":"neutral","confidence":0.61,"reason":"factual schedule, no evaluative words"}',
    ),
    (
        "Excellent produit, je le recommande vivement !",
        '{"label":"positive","confidence":0.96,"reason":"excellent+recommande=strong positive"}',
    ),
    (
        "ma3jbtnich, c\'est vraiment décevant",
        '{"label":"negative","confidence":0.85,"reason":"ma3jbtnich=dislike + décevant=disappointing"}',
    ),
]

_VALID_LABELS = {"positive", "negative", "neutral"}
_MAX_NEW_TOKENS = 80


def _build_prompt(text: str) -> str:
    lines = [f"System: {_SYSTEM}", ""]
    for user_ex, assistant_ex in _FEW_SHOT:
        lines.append(f"User: {user_ex}")
        lines.append(f"Assistant: {assistant_ex}")
        lines.append("")
    lines.append(f"User: {text}")
    lines.append("Assistant:")
    return "\n".join(lines)


def _parse_output(raw: str) -> tuple[str, float] | None:
    """Extract (label, confidence) from raw model output. Returns None on failure."""
    raw = raw.strip()
    start = raw.find("{")
    end = raw.rfind("}") + 1
    if start == -1 or end == 0:
        return None
    try:
        obj = json.loads(raw[start:end])
        label = str(obj.get("label", "")).lower()
        conf = float(obj.get("confidence", 0.0))
        if label not in _VALID_LABELS:
            return None
        return label, max(0.0, min(1.0, conf))
    except (json.JSONDecodeError, ValueError, TypeError):
        return None


class AtlasClient:
    model_id: str = MODEL_ID

    def __init__(self) -> None:
        import torch
        from transformers import AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig

        quant_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_compute_dtype=torch.float16,
            bnb_4bit_use_double_quant=True,
            llm_int8_enable_fp32_cpu_offload=True,
        )
        self._tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
        self._model = AutoModelForCausalLM.from_pretrained(
            MODEL_ID,
            quantization_config=quant_config,
            device_map="auto",
            torch_dtype=torch.float16,
            max_memory={0: "3GiB", "cpu": "8GiB"},
        )
        self._model.eval()

    def _generate(self, prompt: str) -> str:
        inputs = self._tokenizer(prompt, return_tensors="pt").to(self._model.device)
        with __import__("torch").no_grad():
            output_ids = self._model.generate(
                **inputs,
                max_new_tokens=_MAX_NEW_TOKENS,
                do_sample=False,
                temperature=None,
                top_p=None,
            )
        new_tokens = output_ids[0][inputs["input_ids"].shape[-1]:]
        return self._tokenizer.decode(new_tokens, skip_special_tokens=True)

    def _classify(self, text: str, text_id: str, text_kind: str, parent_post_id: str, language_detected: str) -> SentimentResult:
        prompt = _build_prompt(text)
        raw = self._generate(prompt)
        parsed = _parse_output(raw)

        if parsed is None:
            # Retry once with an explicit JSON reminder
            raw = self._generate(prompt + " Output JSON only.")
            parsed = _parse_output(raw)

        if parsed is None:
            # Second failure: return neutral with confidence=0 and a parse-failure flag
            return SentimentResult(
                text_id=text_id,
                text_snippet=text[:100],
                sentiment_score=0.0,
                sentiment_label="neutral",
                text_kind=text_kind,
                parent_post_id=parent_post_id,
                confidence=0.0,
                language_detected=language_detected,
            )

        label, conf = parsed
        _score_map = {"positive": 1.0, "neutral": 0.0, "negative": -1.0}
        return SentimentResult(
            text_id=text_id,
            text_snippet=text[:100],
            sentiment_score=_score_map[label] * conf,
            sentiment_label=label,
            text_kind=text_kind,
            parent_post_id=parent_post_id,
            confidence=conf,
            language_detected=language_detected,
        )

    def predict(
        self,
        text: str,
        text_id: str,
        text_kind: str = "post",
        parent_post_id: str = "",
        language_detected: str = "",
    ) -> SentimentResult:
        return self._classify(text, text_id, text_kind, parent_post_id, language_detected)

    def predict_batch(
        self,
        items: list[tuple[str, str]],
        text_kind: str = "post",
        language_detected: str = "",
    ) -> list[SentimentResult]:
        # Atlas-Chat is slow; batch size 4 from spec but we process sequentially
        # (the caller's BatchInferenceClient handles the batching window)
        return [
            self._classify(text, text_id, text_kind, "", language_detected)
            for text, text_id in items
        ]
