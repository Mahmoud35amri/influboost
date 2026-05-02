"""SQLite-backed sentiment cache.

Key = sha1(text + "|" + model_id + "|" + prompt_version).
On hit: decode result_json into SentimentResult.
On miss: caller computes + writes through.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import sys
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime
from typing import Iterator

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import SentimentResult

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sentiment_cache (
    key TEXT PRIMARY KEY,
    model_id TEXT NOT NULL,
    prompt_version TEXT NOT NULL DEFAULT '',
    text_sha1 TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_model_id ON sentiment_cache(model_id);
"""


def _make_key(text: str, model_id: str, prompt_version: str = "") -> tuple[str, str]:
    """Returns (cache_key, text_sha1)."""
    text_sha1 = hashlib.sha1(text.encode("utf-8")).hexdigest()
    composite = f"{text_sha1}|{model_id}|{prompt_version}"
    cache_key = hashlib.sha1(composite.encode("utf-8")).hexdigest()
    return cache_key, text_sha1


class SentimentCache:
    """Thin SQLite wrapper. Safe to instantiate per process; not multi-writer safe."""

    def __init__(self, db_path: str = ".cache/engine2.sqlite") -> None:
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        with self._conn() as cx:
            cx.executescript(_SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        cx = sqlite3.connect(self.db_path)
        try:
            yield cx
            cx.commit()
        finally:
            cx.close()

    def get(
        self, text: str, model_id: str, prompt_version: str = ""
    ) -> SentimentResult | None:
        key, _ = _make_key(text, model_id, prompt_version)
        with self._conn() as cx:
            row = cx.execute(
                "SELECT result_json FROM sentiment_cache WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return None
        try:
            return SentimentResult(**json.loads(row[0]))
        except (json.JSONDecodeError, TypeError) as e:
            logger.warning("Cache row corrupt for key %s: %s", key, e)
            return None

    def put(
        self,
        text: str,
        result: SentimentResult,
        model_id: str,
        prompt_version: str = "",
    ) -> None:
        key, text_sha1 = _make_key(text, model_id, prompt_version)
        with self._conn() as cx:
            cx.execute(
                """
                INSERT OR REPLACE INTO sentiment_cache
                  (key, model_id, prompt_version, text_sha1, result_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    key,
                    model_id,
                    prompt_version,
                    text_sha1,
                    json.dumps(asdict(result), ensure_ascii=False),
                    datetime.now().isoformat(),
                ),
            )

    def size(self) -> int:
        with self._conn() as cx:
            row = cx.execute("SELECT COUNT(*) FROM sentiment_cache").fetchone()
        return int(row[0])
