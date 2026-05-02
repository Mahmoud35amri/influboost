"""Sentiment orchestrator — the single public entry point for Engine 2 callers.

Usage:
    from engine2.sentiment import classify, classify_batch

    result = classify("rani far7an bzaf", text_id="post_001", country="TN")
    results = classify_batch([("text1", "id1"), ("text2", "id2")], country="MA")

The orchestrator sits between the router and the cache:
  cache hit  → return immediately
  cache miss → route() → write-through → return
"""
from __future__ import annotations

import logging
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import SentimentResult
from .cache import SentimentCache
from .postprocess import postprocess
from .prompts import PROMPT_VERSION
from .router import route, route_batch
from .thresholds import DEFAULT_THRESHOLDS
from .lang_detect import Language

logger = logging.getLogger(__name__)

_DEFAULT_CACHE_PATH = os.path.join(
    os.path.dirname(__file__), "..", ".cache", "engine2.sqlite"
)

# Module-level cache singleton — shared across all calls in a process.
# Can be replaced in tests via engine2.sentiment._cache = SentimentCache(":memory:")
_cache: SentimentCache | None = None


def _get_cache(db_path: str | None = None) -> SentimentCache:
    global _cache
    if _cache is None:
        path = db_path or _DEFAULT_CACHE_PATH
        _cache = SentimentCache(db_path=path)
    return _cache


def _cache_key_model_id(result: SentimentResult) -> tuple[str, str]:
    """Extract (model_id, prompt_version) from a SentimentResult for cache write.

    Atlas-Chat results carry PROMPT_VERSION; BERT results use an empty version.
    We use model_id stored on the result's language_detected field is not enough —
    we need to track model_id separately. Since SentimentResult has no model_id
    field, we embed it in the cache write via the client's model_id attribute.
    This helper is called only after routing, so we pass the model_id explicitly.
    """
    return result.language_detected, ""  # unused; see classify()


def classify(
    text: str,
    text_id: str,
    country: str = "",
    text_kind: str = "post",
    parent_post_id: str = "",
    thresholds: dict[Language, float] | None = None,
    cache_db: str | None = None,
    skip_cache: bool = False,
) -> SentimentResult:
    """Classify a single text. Checks cache first; routes on miss.

    Args:
        text: Raw post or comment text.
        text_id: Unique ID matching Post.post_id or Comment.comment_id.
        country: ISO-2 code ("TN", "MA", "DZ", "LY") — influences Tier-1 model.
        text_kind: "post" or "comment".
        parent_post_id: Set when text_kind=="comment".
        thresholds: Override per-language confidence thresholds.
        cache_db: Path to SQLite file. Defaults to .cache/engine2.sqlite.
        skip_cache: If True, bypass cache read/write (useful for benchmarking).

    Returns:
        SentimentResult
    """
    cache = _get_cache(cache_db)

    # Cache lookup uses a synthetic model key; we use a placeholder since we
    # don't know the model until after routing. We cache on (text, "router", "")
    # so any route change (model swap) is transparent — the key is text-only.
    _MODEL_KEY = "router"
    _PROMPT_KEY = PROMPT_VERSION

    if not skip_cache:
        cached = cache.get(text, model_id=_MODEL_KEY, prompt_version=_PROMPT_KEY)
        if cached is not None:
            # Restore mutable fields that weren't cached (text_id can differ)
            from dataclasses import replace
            cached = replace(cached, text_id=text_id, text_kind=text_kind, parent_post_id=parent_post_id)
            logger.debug("classify: cache hit text_id=%s", text_id)
            return cached

    result = route(
        text=text,
        text_id=text_id,
        country=country,
        text_kind=text_kind,
        parent_post_id=parent_post_id,
        thresholds=thresholds,
    )
    result = postprocess(text, result)

    if not skip_cache:
        cache.put(text, result, model_id=_MODEL_KEY, prompt_version=_PROMPT_KEY)

    return result


def classify_batch(
    items: list[tuple[str, str]],
    country: str = "",
    text_kind: str = "post",
    thresholds: dict[Language, float] | None = None,
    cache_db: str | None = None,
    skip_cache: bool = False,
) -> list[SentimentResult]:
    """Classify a batch of (text, text_id) pairs.

    Cache hits are resolved first; remaining texts are routed as a batch.
    Preserves input order.

    Args:
        items: List of (text, text_id).
        country: ISO-2 code applied to all items.
        text_kind: "post" or "comment".
        thresholds: Override per-language confidence thresholds.
        cache_db: Path to SQLite file.
        skip_cache: Bypass cache for benchmarking.

    Returns:
        List of SentimentResult in the same order as `items`.
    """
    from dataclasses import replace

    cache = _get_cache(cache_db)
    _MODEL_KEY = "router"
    _PROMPT_KEY = PROMPT_VERSION

    results: list[SentimentResult | None] = [None] * len(items)
    miss_indices: list[int] = []

    if not skip_cache:
        for i, (text, text_id) in enumerate(items):
            cached = cache.get(text, model_id=_MODEL_KEY, prompt_version=_PROMPT_KEY)
            if cached is not None:
                results[i] = replace(cached, text_id=text_id, text_kind=text_kind)
            else:
                miss_indices.append(i)
    else:
        miss_indices = list(range(len(items)))

    if miss_indices:
        miss_items = [items[i] for i in miss_indices]
        routed = route_batch(
            miss_items,
            country=country,
            text_kind=text_kind,
            thresholds=thresholds,
        )
        for i, result in zip(miss_indices, routed):
            result = postprocess(items[i][0], result)
            results[i] = result
            if not skip_cache:
                cache.put(items[i][0], result, model_id=_MODEL_KEY, prompt_version=_PROMPT_KEY)

    logger.debug(
        "classify_batch: %d items, %d cache hits, %d routed",
        len(items), len(items) - len(miss_indices), len(miss_indices),
    )

    return results  # type: ignore[return-value]
