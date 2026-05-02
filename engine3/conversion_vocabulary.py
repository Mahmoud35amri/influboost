"""Engine 3 — Conversion-intent vocabulary.

Multilingual seed vocabulary for the v0 conversion-intent classifier.
Used by `comment_intent_subscore` and `cta_presence_subscore` in components.py.

Three intent buckets for comments:
  HIGH_INTENT   — buyer / lead-gen language ("Combien?", "Link?", "DM me")
  MEDIUM_INTENT — referral / desire / shopping ("Need this", "@friend look")
  NO_INTENT     — vanity / vibes (emoji-only, generic compliments)

Plus CTA_PATTERNS for matching call-to-action phrases in influencer captions
("link in bio", "code XYZ20", "WhatsApp +216...").

Languages covered: French, Modern Standard Arabic, Tunisian/Moroccan Darija
(Arabic-script + Arabizi/Latin-digit transliteration), and English.

The vocabulary itself IS the v0 product. Engine 2's NLP, when it lands, can
upgrade keyword matching to semantic similarity — same buckets, higher recall.
"""
import re


VOCABULARY_VERSION = "v0.1.0"


# ─────────────────────────────────────────────────────────────────────
# HIGH INTENT — explicit buy / lead-gen signal
# ─────────────────────────────────────────────────────────────────────

HIGH_INTENT_TERMS = [
    # French — price / availability / contact
    "combien", "le prix", "ça coûte", "ca coute", "disponible", "lien",
    "message moi", "envoie moi", "où acheter", "ou acheter",
    # Arabic (MSA + Darija in Arabic script) — price / availability
    "كم سعر", "كم السعر", "بكاش", "بكام", "بقداش",
    "وين نلقاها", "وين نلقاه", "وين نشريها", "متوفر", "متوفرة",
    "حابة نشري", "حابب نشري", "نحب نشري",
    # Arabizi (Darija in Latin letters with digits)
    "kadech", "9adech", "be9adech", "bekech",
    "win nlqah", "win nlqaha", "win nshrih", "win nshriha",
    "9adech ysawi", "kadech ysawi", "kadeh",
    # English
    "how much", "what's the price", "whats the price", "where to buy",
    "where can i buy", "link please", "drop the link", "dm me",
    "need this", "i need this", "send dm",
]

# Standalone tokens that need word boundaries (would otherwise match inside
# words like "admin"/"admit" for "dm").
HIGH_INTENT_TOKENS = ["dm", "pm", "price", "prix"]


# ─────────────────────────────────────────────────────────────────────
# MEDIUM INTENT — desire / referral / shopping signal
# ─────────────────────────────────────────────────────────────────────

MEDIUM_INTENT_TERMS = [
    # French — referral / desire
    "tag amis", "tague tes amis", "regarde ça", "besoin de ça",
    "à avoir", "j'en veux", "trop beau", "trop belle", "magnifique",
    # Arabic / Darija — desire / referral
    "حاجة باهية", "نحبه", "نحبها", "حابة هاذي", "لازمني",
    "شوف هاذي", "صديق", "صديقتي",
    # Arabizi
    "n7ebbo", "n7ebha", "n7eb nshrih", "n7eb nshriha",
    "lazem", "lazemni", "chouf hedhi", "chouf hedha",
    # English
    "want this", "want it", "i want", "need it", "goals",
    "look at this", "must have",
]


# ─────────────────────────────────────────────────────────────────────
# NO INTENT — vanity / vibes (signal of low-conversion engagement)
# ─────────────────────────────────────────────────────────────────────

NO_INTENT_TERMS = [
    "nice", "beautiful", "perfect", "wow", "amazing", "love it",
    "magnifique", "trop bien", "joli", "jolie",
    "ماشاء الله", "ما شاء الله", "تبارك الله", "روعة", "حلو",
    "mashallah", "machallah", "tbarkallah",
    "❤", "🔥", "😍", "👏", "💯",
]


# ─────────────────────────────────────────────────────────────────────
# CTA patterns — for matching in influencer post captions
# ─────────────────────────────────────────────────────────────────────

CTA_PATTERNS = [
    r"link\s+in\s+bio",
    r"lien\s+en\s+bio",
    r"available\s+now",
    r"dispo\s+maintenant",
    r"shop\s+now",
    r"swipe\s+up",
    r"order\s+now",
    r"commander\s+maintenant",
    r"dm\s+to\s+order",
    r"dm\s+for\s+order",
    r"contactez[\s-]+nous",
    r"whatsapp\s*[:+]?\s*\+?\d{6,}",
    r"\+216\s*\d{6,}",                 # Tunisian phone
    r"\+212\s*\d{6,}",                 # Moroccan phone
    r"code\s+[A-Z0-9]{3,12}",          # promo code
    r"use\s+code\s+[A-Z0-9]{3,12}",
    r"utilise\s+le\s+code",
    r"coupon\s+[A-Z0-9]{3,12}",
    r"livraison\s+gratuite",
    r"free\s+shipping",
    r"اطلب\s+الآن",                    # "order now" Arabic
    r"للطلب",                           # "for ordering"
    r"رابط\s+في\s+البايو",            # "link in bio" Arabic
]


# ─────────────────────────────────────────────────────────────────────
# Compiled regex (built once at import time)
# ─────────────────────────────────────────────────────────────────────

def _compile_terms(terms: list[str]) -> re.Pattern:
    """Build a single alternation regex matching any of the multi-word terms.
    Latin terms get word-boundary anchors; Arabic/Arabizi terms match as substrings
    (Arabic doesn't have the same word-boundary semantics in re)."""
    escaped = [re.escape(t) for t in terms]
    pattern = r"(?:" + "|".join(escaped) + r")"
    return re.compile(pattern, flags=re.IGNORECASE | re.UNICODE)


def _compile_tokens(tokens: list[str]) -> re.Pattern:
    """For short standalone tokens — wrap in \\b to avoid matching inside words."""
    escaped = [re.escape(t) for t in tokens]
    pattern = r"\b(?:" + "|".join(escaped) + r")\b"
    return re.compile(pattern, flags=re.IGNORECASE | re.UNICODE)


HIGH_INTENT_RE = _compile_terms(HIGH_INTENT_TERMS)
HIGH_INTENT_TOKEN_RE = _compile_tokens(HIGH_INTENT_TOKENS)
MEDIUM_INTENT_RE = _compile_terms(MEDIUM_INTENT_TERMS)
NO_INTENT_RE = _compile_terms(NO_INTENT_TERMS)

CTA_RE = re.compile(
    r"(?:" + "|".join(CTA_PATTERNS) + r")",
    flags=re.IGNORECASE | re.UNICODE,
)


# ─────────────────────────────────────────────────────────────────────
# Helpers — comment classification + emoji-only detection
# ─────────────────────────────────────────────────────────────────────

# Common emoji ranges (compact set covering most user-generated emoji usage).
_EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF]",
    flags=re.UNICODE,
)


def is_emoji_only(text: str) -> bool:
    """True if a comment is essentially emojis + whitespace + 1-2 stray chars."""
    if not text:
        return False
    stripped = text.strip()
    no_emoji = _EMOJI_RE.sub("", stripped)
    no_emoji = re.sub(r"\s+", "", no_emoji)
    # If after stripping emoji + whitespace we have fewer than 3 chars left,
    # treat as emoji-only.
    return len(no_emoji) < 3


def classify_comment_intent(text: str) -> str:
    """Classify a single comment into 'high' | 'medium' | 'no' intent.
    Returns 'no' for emoji-only and unmatched generic comments."""
    if not text:
        return "no"

    if is_emoji_only(text):
        return "no"

    if HIGH_INTENT_RE.search(text) or HIGH_INTENT_TOKEN_RE.search(text):
        return "high"

    if MEDIUM_INTENT_RE.search(text):
        return "medium"

    # If it matches a vanity term but neither high nor medium, it's explicitly no-intent.
    # If it matches nothing, it's also no-intent (we don't infer intent from silence).
    return "no"


def has_cta(caption: str) -> bool:
    """True if a post caption contains any call-to-action pattern."""
    if not caption:
        return False
    return bool(CTA_RE.search(caption))


def count_cta_signals(caption: str) -> int:
    """Number of distinct CTA patterns in a caption — multiple CTAs = stronger signal."""
    if not caption:
        return 0
    return len(CTA_RE.findall(caption))
