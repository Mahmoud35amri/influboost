"""Rule-based funnel-stage classifier.

Single public entry point: `classify(text)` returning either:
    (label, confidence, matched_trigger)  — when one or more triggers fire
    None                                  — when no rule fires (caller should
                                            fall back to Atlas-Chat)

Priority order (BUFO > complaint > MUFO > TUFO > off_topic) is applied so
collisions like "ana neshreha behi" resolve to BUFO.

Off-topic detection layers on top:
  - mention-only comments → off_topic with confidence 0.99
  - bare-emoji comments   → returns None (we don't classify intent for pure emoji;
                            sentiment.postprocess already handles them as positive)
"""
from __future__ import annotations

import re

from .intent_lexicon import (
    ARABIC_TRIGGERS_BY_STAGE,
    LATIN_TRIGGERS_BY_STAGE,
    STAGE_BASE_CONFIDENCE,
    STAGE_PRIORITY,
)


_MENTION_ONLY_RE = re.compile(r"^\s*(@[\w.]+\s*)+$")
_EMOJI_RE = re.compile(
    "[\U0001F600-\U0001F64F"
    "\U0001F300-\U0001F5FF"
    "\U0001F680-\U0001F6FF"
    "\U0001F1E0-\U0001F1FF"
    "\U00002700-\U000027BF"
    "\U0001F900-\U0001F9FF"
    "\u2600-\u26FF\u2700-\u27BF]+",
    flags=re.UNICODE,
)
_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


def _is_emoji_only(text: str) -> bool:
    """True when only emoji + variation selectors / zero-width joiners remain."""
    stripped = _EMOJI_RE.sub("", text)
    # Strip Unicode variation selectors (U+FE0F) and zero-width joiners (U+200D)
    stripped = re.sub(r"[\ufe0f\u200d\s]+", "", stripped)
    return len(stripped) == 0


def _is_emoji_dominant(text: str) -> bool:
    """True when text is short and >=70% emoji characters.

    Catches comments like "magnifique 💗", "in love ❤️", "🔥🔥🔥 stunning" —
    these are TUFO/affinity signals, not None.
    """
    if len(text) > 60:
        return False
    emoji_chars = "".join(_EMOJI_RE.findall(text))
    non_space = re.sub(r"\s+", "", text)
    if not non_space:
        return False
    return len(emoji_chars) / len(non_space) >= 0.5


def _normalise_latin(text: str) -> str:
    """Lowercase + strip surrounding punctuation, keep accents.

    We deliberately do NOT strip diacritics — French negative complaints
    rely on é/à/ê/ç. Token boundaries are handled by the matcher.

    Curly quotes (U+2018, U+2019, U+02BC) are normalised to ASCII apostrophe
    so triggers like "j'adore" match "j'adore" (Instagram defaults to curly).
    """
    return text.lower().strip().replace("\u2019", "'").replace("\u2018", "'").replace("\u02bc", "'")


def _scan_latin(text: str, triggers: set[str]) -> str | None:
    """Return the first matching trigger phrase from the set, else None.

    Multi-word phrases are checked as substrings; single tokens are checked
    with word-boundary anchors so e.g. "nechri" doesn't match inside "nechrik".
    """
    lowered = _normalise_latin(text)
    for phrase in triggers:
        # Multi-word triggers → substring match (Darija is space-tolerant)
        if " " in phrase:
            if phrase in lowered:
                return phrase
            continue
        # Single-token triggers → word-boundary anchored
        # Special-handle apostrophes (e.g., "j'achète") — substring is fine
        if "'" in phrase:
            if phrase in lowered:
                return phrase
            continue
        # Pure word — anchor with non-word boundaries
        if re.search(rf"(?<![\w]){re.escape(phrase)}(?![\w])", lowered):
            return phrase
    return None


def _scan_arabic(text: str, triggers: set[str]) -> str | None:
    """Substring match for Arabic-script triggers. Word boundaries don't apply
    cleanly across Arabic script joiners + punctuation, so we accept substring."""
    if not _ARABIC_RE.search(text):
        return None
    for phrase in triggers:
        if phrase in text:
            return phrase
    return None


def _scan_stage(text: str, stage: str) -> str | None:
    """Scan a single stage. Returns matched trigger or None."""
    latin = LATIN_TRIGGERS_BY_STAGE.get(stage, set())
    arabic = ARABIC_TRIGGERS_BY_STAGE.get(stage, set())

    if latin:
        m = _scan_latin(text, latin)
        if m is not None:
            return m
    if arabic:
        m = _scan_arabic(text, arabic)
        if m is not None:
            return m
    return None


def classify(text: str) -> tuple[str, float, str] | None:
    """Run priority-ordered rule scan over `text`.

    Returns:
        (label, confidence, matched_trigger) on match, or
        None when no rule fires (caller should escalate to model).
    """
    stripped = text.strip()
    if not stripped:
        return None

    # Off-topic short-circuit: mention-only comments are never funnel signals.
    if _MENTION_ONLY_RE.match(stripped):
        return ("off_topic", 0.99, "mention_only")

    # Pure-emoji comments are textbook affinity (TUFO) — heart/fire/sparkle
    # reactions to a post. Avoid wasting an Atlas-Chat call on them.
    if _is_emoji_only(stripped):
        return ("TUFO", STAGE_BASE_CONFIDENCE["TUFO"], "emoji_only")

    # Walk stages in priority order; first hit wins.
    for stage in STAGE_PRIORITY:
        match = _scan_stage(stripped, stage)
        if match is not None:
            confidence = STAGE_BASE_CONFIDENCE[stage]
            # Confidence boost for multi-word phrase matches (more specific)
            if " " in match:
                confidence = min(0.99, confidence + 0.05)
            return (stage, confidence, match)

    # Emoji-dominant short comments are affinity signals (TUFO) — catches
    # mixed-language admiration like "magnifique 💗" or "🔥🔥 stunning".
    if _is_emoji_dominant(stripped):
        return ("TUFO", STAGE_BASE_CONFIDENCE["TUFO"], "emoji_dominant")

    return None
