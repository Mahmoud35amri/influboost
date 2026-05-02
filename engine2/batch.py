"""BatchInferenceClient — thin wrapper that groups texts and delegates to
classify_batch(), enforcing the batch-size limits from the spec:
  BERT models: batch_size=32
  Atlas-Chat:  batch_size=4 (handled inside router/atlas_client)

In practice the router already batches internally; this module provides
a uniform interface for callers that want to control chunk size explicitly
(e.g. pipeline.py when processing very large profiles).
"""
from __future__ import annotations

import logging
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import SentimentResult
from .lang_detect import Language
from .sentiment import classify_batch

logger = logging.getLogger(__name__)

_DEFAULT_BERT_BATCH = 32
_DEFAULT_ATLAS_BATCH = 4  # informational; actual batching is inside atlas_client


class BatchInferenceClient:
    """Chunks a large list of texts into batches and calls classify_batch.

    Useful when the caller holds thousands of texts and wants to limit
    peak memory usage or show progress.
    """

    def __init__(
        self,
        country: str = "",
        text_kind: str = "post",
        chunk_size: int = _DEFAULT_BERT_BATCH,
        cache_db: str | None = None,
        skip_cache: bool = False,
        thresholds: dict[Language, float] | None = None,
    ) -> None:
        self.country = country
        self.text_kind = text_kind
        self.chunk_size = chunk_size
        self.cache_db = cache_db
        self.skip_cache = skip_cache
        self.thresholds = thresholds

    def run(self, items: list[tuple[str, str]]) -> list[SentimentResult]:
        """Classify all (text, text_id) pairs, chunked by self.chunk_size.

        Preserves input order.
        """
        results: list[SentimentResult] = []
        total = len(items)

        for start in range(0, total, self.chunk_size):
            chunk = items[start : start + self.chunk_size]
            logger.debug(
                "BatchInferenceClient: chunk %d-%d / %d",
                start, start + len(chunk), total,
            )
            chunk_results = classify_batch(
                chunk,
                country=self.country,
                text_kind=self.text_kind,
                thresholds=self.thresholds,
                cache_db=self.cache_db,
                skip_cache=self.skip_cache,
            )
            results.extend(chunk_results)

        return results
