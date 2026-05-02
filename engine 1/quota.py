"""
Engine 1 — Quota awareness.

EnsembleData has a hard daily unit cap (error 495 — "All daily units used").
The /customer/get-used-units endpoint is FREE (0 units), so we hit it at
session start to surface remaining budget before making paid calls.
"""
import datetime as _dt

import requests

from .config import API_TOKEN, log


CUSTOMER_API = "https://ensembledata.com/apis/customer"


class QuotaExhaustedError(RuntimeError):
    """Raised when EnsembleData returns error 495 (all daily units used)."""


def get_used_units(date: str | None = None) -> dict | None:
    """
    Returns the per-platform unit usage for the given date (YYYY-MM-DD,
    defaults to today). Costs 0 units. Returns None on transport failure.

    Example response: {"data": {"tiktok": 23, "instagram": 8, ...}}
    """
    if not API_TOKEN:
        log.warning("Cannot check quota — ENSEMBLEDATA_API_TOKEN unset")
        return None

    date = date or _dt.date.today().isoformat()
    try:
        r = requests.get(
            f"{CUSTOMER_API}/get-used-units",
            params={"token": API_TOKEN, "date": date},
            timeout=10,
        )
        r.raise_for_status()
        return r.json()
    except Exception as e:
        log.warning(f"quota check failed: {e}")
        return None


def log_quota() -> None:
    """Log today's per-platform unit usage to stdout. Safe to call at startup."""
    info = get_used_units()
    if not info:
        return
    data = info.get("data", info)
    if isinstance(data, dict):
        total = sum(v for v in data.values() if isinstance(v, (int, float)))
        breakdown = ", ".join(f"{k}={v}" for k, v in data.items() if isinstance(v, (int, float)))
        log.info(f"Quota — units used today: {total} ({breakdown})")
    else:
        log.info(f"Quota response: {info}")
