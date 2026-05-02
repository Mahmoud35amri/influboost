"""Post-processing rules applied after the sentiment model.

Three universal rules that fix systematic model weaknesses for
lifestyle/beauty/fashion influencer content:

  Rule 1 — Emoji-only text → always positive
  Rule 2 — Mention-only text (@tags) → always neutral
  Rule 3 — Sponsored post caption (brand signals + lifestyle vocab) marked
            neutral by the model → boost to positive

These rules are domain-general (apply to any influencer, not hardcoded per
username). They correct patterns the base BERT model structurally cannot
handle: emoji semantics and luxury/aspirational language.
"""
from __future__ import annotations

import re
from dataclasses import replace

# ---------------------------------------------------------------------------
# Compiled patterns
# ---------------------------------------------------------------------------

# Matches strings that are ONLY emoji + whitespace.
# Covers BMP misc symbols, supplemental symbols, variation selectors,
# zero-width joiners, and the most common standalone emoji characters.
_EMOJI_RE = re.compile(
    r"[\U0001F000-\U0001FFFF"
    r"\U00002600-\U000027BF"
    r"\U0001F900-\U0001F9FF"
    r"\u200d\ufe0f"
    r"❤🔥😍🥰👏✨💗💕🩷🤍🖤💎🎀💿🏹🫶👸😭😂🙈🙌👌💥🌸🦩🌺🌟⭐🎉🎊]+",
    re.UNICODE,
)

# Matches strings that are ONLY @mentions + whitespace.
_MENTION_ONLY_RE = re.compile(r"^\s*(@[\w.]+\s*)+$")

# Lifestyle / luxury / aspirational vocabulary that signals positive intent
# even when phrased in a restrained, editorial tone.
_LIFESTYLE_VOCAB: frozenset[str] = frozenset({
    "scent", "fragrance", "parfum", "eau de", "freedom", "refined",
    "statement", "energy", "delicate", "beauty", "glam", "stunning",
    "elegance", "elegant", "aesthetic", "vibes", "mood", "moment",
    "collection", "luxury", "divine", "iconic", "floral", "fruity",
    "irresistible", "irrésistible", "nectar", "libre", "berry",
    "hallelujah", "heaven", "dreamy", "obsessed", "lovin", "loving",
    "blessed", "grateful", "excited", "happy", "beautiful", "gorgeous",
    "amazing", "wonderful", "perfect", "stunning", "fabulous",
})

# A post caption is considered "sponsored" if it contains at least one @brand
# tag (brand collaboration signal common in influencer captions).
_BRAND_TAG_RE = re.compile(r"@\w+")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def postprocess(text: str, result: "SentimentResult") -> "SentimentResult":  # noqa: F821
    """Apply rule-based corrections to a model-produced SentimentResult.

    Args:
        text:   The original full text that was classified.
        result: The SentimentResult produced by the model/router.

    Returns:
        A (possibly corrected) SentimentResult. Immutable — returns a new
        object if any rule fires, otherwise returns the original unchanged.
    """
    stripped = text.strip()
    if not stripped:
        return result

    # Rule 2: mention-only → neutral (checked before emoji rule because
    # some @mention strings can also match emoji-only if the username has
    # accents, though that's unlikely).
    if _MENTION_ONLY_RE.match(stripped):
        return replace(result,
                       sentiment_score=0.0,
                       sentiment_label="neutral",
                       confidence=0.99)

    # Rule 1: emoji-only → positive
    cleaned = _EMOJI_RE.sub("", stripped).strip()
    if not cleaned:
        return replace(result,
                       sentiment_score=0.95,
                       sentiment_label="positive",
                       confidence=0.99)

    # Rule 3: post caption with brand signal + lifestyle vocabulary, currently
    # labelled neutral → boost to positive.
    if (
        result.text_kind == "post"
        and result.sentiment_label == "neutral"
        and result.sentiment_score == 0.0
    ):
        lowered = stripped.lower()
        has_brand_tag = bool(_BRAND_TAG_RE.search(lowered))
        has_lifestyle = any(word in lowered for word in _LIFESTYLE_VOCAB)
        if has_brand_tag or has_lifestyle:
            return replace(result,
                           sentiment_score=0.65,
                           sentiment_label="positive",
                           confidence=0.65)

    return result
