"""Router — language-aware Tier-1 selection + confidence-based Tier-2 escalation.

Flow:
  1. Detect language via lang_detect.detect()
  2. Pick the best Tier-1 BERT client for (language, country)
  3. If Tier-1 confidence >= τ_lang → return
  4. Else escalate to Atlas-Chat (Tier-2); return whichever result has higher confidence
"""
from __future__ import annotations

import logging
from functools import lru_cache

from .lang_detect import Language, detect as detect_language
from .thresholds import DEFAULT_THRESHOLDS

logger = logging.getLogger(__name__)


# ── Lazy singleton loaders ─────────────────────────────────────────────────────
# Models are loaded once on first use; importing this module does NOT load them.

@lru_cache(maxsize=1)
def _marbert() -> object:
    from .models.marbert_sent_client import MARBERTSentimentClient
    return MARBERTSentimentClient()


@lru_cache(maxsize=1)
def _atlas() -> object:
    from .models.atlas_client import AtlasClient
    return AtlasClient()


# ── Tier-1 selection ───────────────────────────────────────────────────────────

def _pick_tier1(lang: Language, country: str) -> object:  # noqa: ARG001
    """Return the Tier-1 client for this language.

    MARBERT is the default for all Arabic-script routes (70% vs CAMeLBERT-DA 60%).
    Arabizi / French / Mixed thresholds are set to 0.99 so Tier-1 is always bypassed
    and those texts route directly to Atlas-Chat Tier-2.
    """
    return _marbert()


# ── Public API ─────────────────────────────────────────────────────────────────

def route(
    text: str,
    text_id: str,
    country: str = "",
    text_kind: str = "post",
    parent_post_id: str = "",
    thresholds: dict[Language, float] | None = None,
) -> "SentimentResult":  # noqa: F821 — imported below to avoid circular import
    """Detect language, classify with Tier-1, escalate to Tier-2 if needed.

    Args:
        text: Raw post or comment text.
        text_id: Unique ID (Post.post_id or Comment.comment_id).
        country: ISO-2 country code of the influencer ("TN", "MA", "DZ", "LY").
        text_kind: "post" or "comment".
        parent_post_id: Set when text_kind=="comment".
        thresholds: Override DEFAULT_THRESHOLDS (used by calibrate.py).

    Returns:
        SentimentResult with the highest-confidence prediction.
    """
    from models import SentimentResult  # local import to avoid circular at module level

    τ = thresholds if thresholds is not None else DEFAULT_THRESHOLDS

    lang = detect_language(text)
    logger.debug("route: text_id=%s lang=%s country=%s", text_id, lang, country)

    tier1 = _pick_tier1(lang, country)
    r1 = tier1.predict(  # type: ignore[union-attr]
        text=text,
        text_id=text_id,
        text_kind=text_kind,
        parent_post_id=parent_post_id,
        language_detected=lang.value,
    )

    threshold = τ.get(lang, DEFAULT_THRESHOLDS.get(lang, 0.78))

    if r1.confidence >= threshold:
        logger.debug("route: Tier-1 accepted (conf=%.3f >= τ=%.3f)", r1.confidence, threshold)
        return r1

    # Escalate to Tier-2
    logger.debug(
        "route: Tier-1 escalating (conf=%.3f < τ=%.3f) → Atlas-Chat", r1.confidence, threshold
    )
    r2 = _atlas().predict(  # type: ignore[union-attr]
        text=text,
        text_id=text_id,
        text_kind=text_kind,
        parent_post_id=parent_post_id,
        language_detected=lang.value,
    )

    # Always trust Atlas when we escalated: Tier-1 is known-bad for this language/confidence.
    # (Tier-1 can output high-confidence wrong answers on French/Arabizi/Mixed.)
    logger.debug(
        "route: Tier-2 done (r1_conf=%.3f r2_conf=%.3f) → using r2",
        r1.confidence, r2.confidence,
    )
    return r2


def route_batch(
    items: list[tuple[str, str]],
    country: str = "",
    text_kind: str = "post",
    thresholds: dict[Language, float] | None = None,
) -> "list[SentimentResult]":  # noqa: F821
    """Batch routing: group items by language, run each group through its Tier-1
    client in one batched call, then escalate low-confidence items to Atlas-Chat.

    Args:
        items: List of (text, text_id) tuples.
        country: ISO-2 country code applied to all items in this batch.
        text_kind: "post" or "comment".
        thresholds: Override DEFAULT_THRESHOLDS.

    Returns:
        List of SentimentResult in the same order as `items`.
    """
    from models import SentimentResult  # local import

    τ = thresholds if thresholds is not None else DEFAULT_THRESHOLDS

    # 1. Detect language for every item
    langs = [detect_language(text) for text, _ in items]

    # 2. Group by (language, tier1_client) preserving original index
    groups: dict[int, list[tuple[int, str, str]]] = {}  # client_id → [(orig_idx, text, text_id)]
    client_map: dict[int, object] = {}

    for idx, ((text, text_id), lang) in enumerate(zip(items, langs)):
        client = _pick_tier1(lang, country)
        cid = id(client)
        if cid not in groups:
            groups[cid] = []
            client_map[cid] = client
        groups[cid].append((idx, text, text_id))

    # 3. Run each group as a batch through its Tier-1 client
    results: list[SentimentResult | None] = [None] * len(items)

    for cid, group in groups.items():
        client = client_map[cid]
        batch_items = [(text, tid) for _, text, tid in group]
        batch_langs = [langs[orig_idx] for orig_idx, _, _ in group]
        # All items in a group share the same client; language_detected per item
        # is passed as the detected language string
        for (orig_idx, text, text_id), lang, r1 in zip(
            group,
            batch_langs,
            client.predict_batch(batch_items, text_kind=text_kind),  # type: ignore[union-attr]
        ):
            # Patch language_detected onto result (batch call uses group-level lang)
            from dataclasses import replace as _replace
            r1 = _replace(r1, language_detected=lang.value)
            results[orig_idx] = r1

    # 4. Collect low-confidence items for Tier-2 escalation
    escalate_indices = [
        i for i, (r, lang) in enumerate(zip(results, langs))
        if r is not None and r.confidence < τ.get(lang, 0.78)
    ]

    if escalate_indices:
        atlas = _atlas()
        escalate_batch = [(items[i][0], items[i][1]) for i in escalate_indices]
        tier2_results = atlas.predict_batch(escalate_batch, text_kind=text_kind)  # type: ignore[union-attr]
        for i, r2 in zip(escalate_indices, tier2_results):
            r1 = results[i]
            from dataclasses import replace as _replace
            r2 = _replace(r2, language_detected=langs[i].value)
            results[i] = r2  # Atlas result always wins on escalation  # type: ignore[operator]

    return results  # type: ignore[return-value]
