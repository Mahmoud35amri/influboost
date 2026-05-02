"""Per-language calibrated confidence thresholds.

Seeds live here as DEFAULT_THRESHOLDS. After running benchmark/calibrate.py,
this file is overwritten with optimized values. Router imports from here.
"""
from __future__ import annotations

from .lang_detect import Language


DEFAULT_THRESHOLDS: dict[Language, float] = {
    Language.ARABIC: 0.78,
    Language.DARIJA_AR: 0.78,
    Language.DARIJA_ARABIZI: 0.99,  # no valid Arabizi sentiment head — always escalate to Atlas
    Language.FRENCH: 0.99,          # BERT models output confident-wrong neutral on French — always escalate
    Language.ENGLISH: 0.85,
    Language.MIXED: 0.99,           # always escalate
    Language.UNKNOWN: 0.99,
}
