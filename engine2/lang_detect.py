"""Language detection: Arabic script ratio + Arabizi heuristic + fasttext fallback.

Returns a Language enum value. The router uses this to pick a Tier-1 model.

We deliberately do *not* import fasttext at module top-level — it is an optional
dependency and we want lang_detect to work for the Arabic + Arabizi paths even
when fasttext is unavailable (e.g. CI / mock mode).
"""
from __future__ import annotations

import logging
import re
from enum import Enum

logger = logging.getLogger(__name__)


class Language(str, Enum):
    ARABIC = "arabic"               # Arabic script, MSA-leaning
    DARIJA_AR = "darija_ar"         # Arabic script, dialect-leaning
    DARIJA_ARABIZI = "darija_arabizi"  # Latin + Arabic-digit substitutions
    FRENCH = "french"
    ENGLISH = "english"
    MIXED = "mixed"
    UNKNOWN = "unknown"


# Digits that substitute Arabic letters in Arabizi: 3=ع, 5=خ, 6=ط, 7=ح, 8=غ, 9=ق
ARABIZI_DIGITS = frozenset({"3", "5", "6", "7", "8", "9"})

# Common Maghrebi dialect markers in Latin script
DARIJA_LATIN_TOKENS = frozenset({
    "machi", "mashi", "wallah", "hbibi", "khoya", "khouya",
    "bzaf", "barcha", "yezi", "rani", "mabrouk", "tbarkellah",
    "ma3jbnich", "ma3jbtnich", "wch7al", "ghedwa", "9otli",
    # additional Tunisian/Maghrebi markers
    "chahitni", "fyena", "ntab3ou", "yaarfou", "sahbi", "wellouh",
    "khaloha", "beinatha", "dhaw9", "mazel", "barka", "zebi",
    "fl", "wleh", "youta", "youti", "benti", "yosser", "nessma",
    "kayen", "lazem", "mte3", "3andi", "3andek", "nekteb",
})

# Arabic-script dialect markers: tags that lift "arabic" to "darija_ar"
DARIJA_ARABIC_TOKENS = frozenset({
    "بزاف", "برشا", "راه", "راني", "كي", "تو", "هاد", "بنين",
    "موش", "ماشي", "شنو", "خويا", "حبيبي", "يزي", "ولاو",
})

_ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_WORD_RE = re.compile(r"\b\w+\b")


def _script_ratios(text: str) -> tuple[float, float]:
    """Return (arabic_ratio, latin_ratio) over alpha+digit characters."""
    arabic = len(_ARABIC_CHAR_RE.findall(text))
    latin = len(_LATIN_CHAR_RE.findall(text))
    total = arabic + latin
    if total == 0:
        return 0.0, 0.0
    return arabic / total, latin / total


def _has_arabizi_features(text: str) -> bool:
    """Detect Arabizi: any word with both a digit-substitute and a Latin char,
    OR a known Latin Darija marker token.

    Handles digit-at-start (9ahwa), digit-at-end (dhaw9), and digit-in-middle (ma3ak).
    """
    for word in _WORD_RE.findall(text):
        has_digit = any(c in ARABIZI_DIGITS for c in word)
        has_latin = bool(_LATIN_CHAR_RE.search(word))
        if has_digit and has_latin:
            return True
    lowered_tokens = {t.lower().strip(".,!?\"'()") for t in text.split()}
    return bool(lowered_tokens & DARIJA_LATIN_TOKENS)


def _has_darija_arabic_markers(text: str) -> bool:
    return any(tok in text for tok in DARIJA_ARABIC_TOKENS)


def _fasttext_detect(text: str) -> str | None:
    """Lazy language detection. Returns 2-letter ISO code or None on any failure."""
    try:
        from langdetect import detect as _detect  # type: ignore[import-not-found]
        result = _detect(text.replace("\n", " "))
        return result
    except ImportError:
        return None
    except Exception as e:  # pragma: no cover - defensive
        logger.debug("langdetect failed: %s", e)
        return None


def detect(text: str) -> Language:
    """Classify a snippet into one of the Language enum values.

    Order matters:
      1. Arabic-script majority -> ARABIC, upgraded to DARIJA_AR if dialect markers.
      2. Arabizi features -> DARIJA_ARABIZI.
      3. ~Even script mix -> MIXED.
      4. Latin majority -> fasttext (FRENCH / ENGLISH), else UNKNOWN.
      5. Empty / unknown -> UNKNOWN.
    """
    if not text or not text.strip():
        return Language.UNKNOWN

    arabic_ratio, latin_ratio = _script_ratios(text)

    if arabic_ratio >= 0.6:
        return Language.DARIJA_AR if _has_darija_arabic_markers(text) else Language.ARABIC

    if _has_arabizi_features(text):
        return Language.DARIJA_ARABIZI

    # Mixed script: roughly balanced Arabic + Latin
    if arabic_ratio >= 0.3 and latin_ratio >= 0.3:
        return Language.MIXED

    if latin_ratio >= 0.6:
        code = _fasttext_detect(text)
        if code == "fr":
            return Language.FRENCH
        if code == "en":
            return Language.ENGLISH
        # Cheap heuristic fallback when fasttext unavailable
        lowered = text.lower()
        french_markers = (" le ", " la ", " les ", " est ", " une ", " avec ", "merci", "très", "déjà", "c'est", "j'ai", "vraie")
        english_markers = (" the ", " is ", " and ", " with ", "love", "thank", "follow", "amazing")
        if any(m in lowered for m in french_markers):
            return Language.FRENCH
        if any(m in lowered for m in english_markers):
            return Language.ENGLISH
        return Language.UNKNOWN

    return Language.UNKNOWN
