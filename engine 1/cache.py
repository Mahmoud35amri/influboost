"""
Engine 1 — Disk cache for EnsembleData API responses.

EnsembleData has no rate limit but a hard daily unit cap (error 495).
Caching makes development iteration free — only the first call per
(endpoint, params) costs units. Re-runs read from disk.

Cache files live under engine 1/.cache/ and are JSON-serialized .data
payloads exactly as returned by the SDK.
"""
import json
import hashlib
import os

from .config import CACHE_DIR, log


def _key(endpoint: str, params: dict) -> str:
    """Deterministic filename from endpoint + params."""
    serialized = json.dumps(params, sort_keys=True, default=str)
    h = hashlib.sha1(f"{endpoint}|{serialized}".encode()).hexdigest()[:16]
    safe_endpoint = endpoint.replace("/", "_").replace(" ", "_")
    return f"{safe_endpoint}_{h}.json"


def _path(endpoint: str, params: dict) -> str:
    return os.path.join(CACHE_DIR, _key(endpoint, params))


def get(endpoint: str, params: dict):
    """Return cached value or None if absent / unreadable."""
    p = _path(endpoint, params)
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        log.warning(f"cache read failed for {endpoint}: {e}")
        return None


def put(endpoint: str, params: dict, value) -> None:
    """Persist value. Silent on failure — cache is best-effort."""
    p = _path(endpoint, params)
    try:
        with open(p, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False)
    except Exception as e:
        log.warning(f"cache write failed for {endpoint}: {e}")


def clear() -> int:
    """Wipe the cache. Returns number of files removed."""
    if not os.path.isdir(CACHE_DIR):
        return 0
    n = 0
    for fname in os.listdir(CACHE_DIR):
        if fname.endswith(".json"):
            try:
                os.remove(os.path.join(CACHE_DIR, fname))
                n += 1
            except OSError:
                pass
    return n
