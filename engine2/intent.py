"""Funnel-stage intent classifier — sibling of authenticity.py.

Public entry point:
    analyze(profile) -> (FunnelReport, dict[comment_id, (label, confidence, source)])

Architecture:
    1. For each comment, try rule scanner (engine2.intent_rules.classify).
    2. If rules return None, fall back to Atlas-Chat with the intent prompt
       (reusing the lazy-loaded singleton from engine2.router._atlas).
    3. Aggregate per-stage ratios, per-post breakdown, top-confidence examples.
    4. Compute buy_intent_score = bufo_ratio + 0.5 * mufo_ratio.

Posts are NOT classified — funnel intent is an audience signal, not a content
signal. Their intent_label stays "".

Caching: in-memory dict keyed by comment text. SQLite extension is post-MVP.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from collections import defaultdict

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import FunnelReport, InfluencerProfile

from . import intent_rules
from .intent_lexicon import LEXICON_VERSION
from .intent_prompts import VALID_INTENT_LABELS, build_intent_prompt

logger = logging.getLogger(__name__)


# ── In-memory intent cache (per-process) ──────────────────────────────────────
# Keyed on raw comment text. Atlas-Chat is deterministic with do_sample=False
# so identical text always yields identical output.
_INTENT_CACHE: dict[str, tuple[str, float, str]] = {}


# ── Atlas-Chat fallback ───────────────────────────────────────────────────────

def _atlas_classify(text: str) -> tuple[str, float] | None:
    """Call Atlas-Chat with the intent prompt. Returns (label, conf) or None on failure."""
    try:
        from .router import _atlas  # reuses lazy LRU singleton
        atlas = _atlas()
    except Exception as exc:
        logger.error("Atlas-Chat unavailable for intent fallback: %s", exc)
        return None

    prompt = build_intent_prompt(text)
    try:
        # _generate is the underlying text generator. We re-use it rather than
        # _classify (which is sentiment-specific).
        raw = atlas._generate(prompt)  # type: ignore[attr-defined]
    except Exception as exc:
        logger.warning("Atlas-Chat intent generation failed: %s", exc)
        return None

    # Parse JSON object from raw output
    raw = raw.strip()
    start = raw.find("{")
    end = raw.rfind("}") + 1
    if start == -1 or end == 0:
        return None
    try:
        obj = json.loads(raw[start:end])
        label = str(obj.get("label", "")).strip()
        conf = float(obj.get("confidence", 0.0))
    except (json.JSONDecodeError, ValueError, TypeError):
        return None

    if label not in VALID_INTENT_LABELS:
        return None
    return label, max(0.0, min(1.0, conf))


def _classify_one(text: str) -> tuple[str, float, str]:
    """Hybrid classifier: rules first, model fallback. Returns (label, conf, source).

    Possible sources:
        "rules"           — rule fired, high confidence
        "model"           — Atlas-Chat returned a label
        "model_fallback"  — Atlas-Chat unavailable or unparseable; default to "none"
    """
    if text in _INTENT_CACHE:
        return _INTENT_CACHE[text]

    rule_result = intent_rules.classify(text)
    if rule_result is not None:
        label, conf, _trigger = rule_result
        out = (label, conf, "rules")
        _INTENT_CACHE[text] = out
        return out

    model_result = _atlas_classify(text)
    if model_result is not None:
        label, conf = model_result
        out = (label, conf, "model")
        _INTENT_CACHE[text] = out
        return out

    # Last-resort default — "none" with low confidence
    out = ("none", 0.30, "model_fallback")
    _INTENT_CACHE[text] = out
    return out


# ── Aggregation ───────────────────────────────────────────────────────────────

_STAGES_TRACKED = ("BUFO", "MUFO", "TUFO", "complaint", "off_topic", "none")
_TOP_EXAMPLES_K = 5


def _empty_stage_dict() -> dict[str, int]:
    return {stage: 0 for stage in _STAGES_TRACKED}


def analyze(profile: InfluencerProfile) -> tuple[FunnelReport, dict[str, tuple[str, float, str]]]:
    """Classify every comment in `profile`, return aggregate FunnelReport + per-comment labels.

    Returns:
        (FunnelReport, {comment_id: (label, confidence, source)})
    """
    per_comment: dict[str, tuple[str, float, str]] = {}
    per_post_counts: dict[str, dict[str, int]] = {}
    examples_by_stage: dict[str, list[dict]] = {
        "BUFO": [], "MUFO": [], "complaint": [],
    }

    rules_count = 0
    model_count = 0
    total = 0

    for post in profile.posts:
        post_counts = _empty_stage_dict()
        for comment in post.comments:
            text = comment.text.strip()
            if not text:
                continue
            label, conf, source = _classify_one(text)
            per_comment[comment.comment_id] = (label, conf, source)
            post_counts[label] = post_counts.get(label, 0) + 1
            total += 1
            if source == "rules":
                rules_count += 1
            elif source in ("model", "model_fallback"):
                model_count += 1

            # Capture top-confidence examples for engine 4 / dashboard
            if label in examples_by_stage:
                examples_by_stage[label].append({
                    "comment_id": comment.comment_id,
                    "post_id": post.post_id,
                    "text": comment.text[:140],
                    "confidence": round(conf, 3),
                    "source": source,
                })
        per_post_counts[post.post_id] = post_counts

    # ── Aggregates ─────────────────────────────────────────────────────────────
    overall_counts = _empty_stage_dict()
    for counts in per_post_counts.values():
        for stage, n in counts.items():
            overall_counts[stage] = overall_counts.get(stage, 0) + n

    def _ratio(stage: str) -> float:
        return overall_counts.get(stage, 0) / total if total > 0 else 0.0

    bufo = _ratio("BUFO")
    mufo = _ratio("MUFO")
    tufo = _ratio("TUFO")
    complaint = _ratio("complaint")
    off_topic = _ratio("off_topic")
    none_r = _ratio("none")

    buy_intent = bufo + 0.5 * mufo  # weighted: BUFO full credit, MUFO half-credit

    # Top examples: sort descending by confidence
    for stage in examples_by_stage:
        examples_by_stage[stage].sort(key=lambda e: e["confidence"], reverse=True)
        examples_by_stage[stage] = examples_by_stage[stage][:_TOP_EXAMPLES_K]

    # Per-post funnel ratios (not raw counts) for engine 3/4 consumption
    per_post_funnel: dict[str, dict[str, float]] = {}
    for pid, counts in per_post_counts.items():
        n = sum(counts.values())
        if n == 0:
            per_post_funnel[pid] = {stage: 0.0 for stage in _STAGES_TRACKED}
            continue
        per_post_funnel[pid] = {
            stage: round(counts.get(stage, 0) / n, 4) for stage in _STAGES_TRACKED
        }

    report = FunnelReport(
        username=profile.username,
        platform=profile.platform,
        bufo_ratio=round(bufo, 4),
        mufo_ratio=round(mufo, 4),
        tufo_ratio=round(tufo, 4),
        complaint_ratio=round(complaint, 4),
        off_topic_ratio=round(off_topic, 4),
        none_ratio=round(none_r, 4),
        buy_intent_score=round(buy_intent, 4),
        total_comments_classified=total,
        rules_only_count=rules_count,
        model_fallback_count=model_count,
        per_post_funnel=per_post_funnel,
        top_bufo_examples=examples_by_stage["BUFO"],
        top_mufo_examples=examples_by_stage["MUFO"],
        top_complaint_examples=examples_by_stage["complaint"],
        lexicon_version=LEXICON_VERSION,
    )

    logger.info(
        "intent.analyze: total=%d rules=%d model=%d "
        "bufo=%.3f mufo=%.3f tufo=%.3f complaint=%.3f buy_intent=%.3f",
        total, rules_count, model_count,
        bufo, mufo, tufo, complaint, buy_intent,
    )

    return report, per_comment
