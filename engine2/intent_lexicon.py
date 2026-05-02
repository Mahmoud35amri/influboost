"""Funnel-stage lexicon for Tunisian/Maghrebi Darija + Arabic + French + English.

Each stage maps to a set of trigger phrases. The rule scanner in `intent_rules.py`
priorities them in the order:

    BUFO  >  complaint  >  MUFO  >  TUFO  >  off_topic

so a single comment that hits multiple stages collapses to the
highest-funnel-relevance label.

Lexicons are intentionally curated, not generated. Each phrase is auditable:
when a comment is labelled BUFO, you can point at the exact trigger that fired.

Tokens are matched case-insensitively as whole-word patterns (regex \\b boundaries),
except for Arabic-script triggers where word boundaries don't apply — there we
match as substring.

LEXICON_VERSION bumps invalidate intent caches downstream.
"""
from __future__ import annotations

LEXICON_VERSION = "v1"


# ───────────────────────────────────────────────────────────────────────────────
# BUFO — Bottom of Funnel (explicit buy intent / conversion-ready)
# ───────────────────────────────────────────────────────────────────────────────
# These signal a user actively committing to (or close to) a purchase.

BUFO_TRIGGERS_LATIN: set[str] = {
    # Tunisian Arabizi — "I'll buy it / I want to buy"
    "nechri", "nechreha", "nechrih", "nechriw",
    "nheb nechri", "nheb nechreha", "nheb nechrih",
    "bch nechri", "bch nechreha", "bch nechrih", "bch nechreh",
    "ana nechri", "ana neshreha", "ana nechreha",
    "lezem nechri", "lezem nechreha",
    # Moroccan Darija — "bghi nechri / shrit"
    "bghit nechri", "baghi nechri", "baghi nshri",
    "ghadi nshri", "ghadi nchri",
    # Past-tense purchase confirmation
    "chrit", "chriit", "chreitha", "shrit", "chritha",
    "ordrit", "ordreina", "command", "commandit", "commandeit", "j'ai commandé",
    # "Give me one / send me one" — direct request
    "3atini wahda", "3tini", "3atini",
    # Stock-availability questions (close to BUFO — purchase-ready)
    "still available", "still in stock", "encore dispo",
    "mawjouda lyoum", "fama lyoum",
    # Action verbs
    "i'll buy", "i will buy", "i want to buy", "buying this", "ordering",
    "je vais acheter", "j'achète", "j'achete",
    # Direct response to CTA
    "where do i buy", "where can i buy", "win nechreha", "win nechri",
    "kifech najem nechri", "kifech najem nechreha",
    "send link to buy", "lien pour acheter",
    # DM / size / takeaway commitments
    "dm sent", "dm me link", "i'll dm you", "j'envoie dm",
    # Tunisian: I'm taking this / I want this
    "bch nakhdhaha", "nakhdhaha", "bch nekhdhaha",
    "nekhouha", "nakhdha",
    "nheb wahda", "nheb hedhi",
}

BUFO_TRIGGERS_ARABIC: set[str] = {
    # Arabic-script — "I'll buy / I want to buy"
    "نشري", "نشريها", "نشريه", "نشريو",
    "بش نشري", "بش نشريها", "بش نشريه",
    "نحب نشري", "نحب نشريها",
    "أنا نشري", "انا نشري",
    "اشتريت", "شريت", "شريتها",
    "بغيت نشري", "بغي نشري",
    "اعطيني واحدة", "عطيني",
    "وين نشريها", "كيفاش نشري",
    "بش ناخذها", "نحبها",
    "موجودة اليوم", "فما اليوم",
    "ابعثلي اللينك", "ابعتلي اللينك",
}


# ───────────────────────────────────────────────────────────────────────────────
# MUFO — Middle of Funnel (consideration / info-seeking)
# ───────────────────────────────────────────────────────────────────────────────
# Audience is researching: price, where, how, size, color, etc.

MUFO_TRIGGERS_LATIN: set[str] = {
    # Price questions
    "kadech", "b kadech", "bkadech", "b9adech", "9adech",
    "combien", "combien ça coûte", "c'est combien", "ca coute combien",
    "how much is", "how much for", "how much does", "how much do",
    "what's the price", "what is the price", "price?", "prix?", "prix svp",
    "b9aech", "b 9adech",
    # Where to find / availability — multi-word only to avoid FP on bare "fin"/"win"
    "fin tal9aha", "fin nelguèha", "fin nelqaha", "fin tal9itha",
    "win tal9aha", "win nelqaha", "win tal9itha", "win najem",
    "where can i find", "where to find", "where to get", "où trouver",
    "où je peux trouver", "où acheter",
    # How to / process — multi-word only (bare "kifech" too ambiguous in code-switch)
    "kifech najem", "kifech ndir", "kifech nekhdhaha", "kifech nshri",
    "how do i", "how can i", "comment faire", "comment je peux",
    # Availability check
    "dispo", "dispo?", "available", "available?", "en stock", "en stock?",
    "mawjouda", "mawjoudha", "fama", "fama?", "kayen", "kayna",
    "still got", "any left",
    # Product specifics
    "size?", "taille?", "what size", "quelle taille", "color?", "couleur?",
    "what color", "quelle couleur",
    "ingredients", "ingrédients", "composition",
    # Link / DM (info-seeking, not commitment)
    "link?", "lien?", "drop the link", "drop link", "send link", "envoie lien",
    "dm please", "dm svp", "dm me", "dm?",
    # Reviews / opinions
    "vraiment efficace", "ça marche", "does it work", "is it good",
    "review", "avis", "opinion",
    # General info request
    "more info", "plz info", "tell me more", "info svp", "details",
    "what is it", "c'est quoi", "qu'est-ce que c'est",
}

MUFO_TRIGGERS_ARABIC: set[str] = {
    # Price
    "بقداش", "قداش", "ب قداش", "بكاديش", "كاديش",
    "السعر", "بكام", "كم",
    # Where
    "وين", "فين", "وين نلقاها", "فين نلقاها",
    # How
    "كيفاش", "كيف", "كيفاش نجم", "كيف نشري",
    # Availability
    "موجودة", "موجود", "فما", "كاين", "كاينة", "كائن",
    # Specifics
    "الحجم", "اللون", "المقاس", "حجم؟", "مقاس؟",
    # Link / DM
    "اللينك", "لينك", "ابعتلي", "ابعثلي",
    # Info
    "شنوا", "شنية", "شني", "شنوة هذي", "اعطيني تفاصيل",
}


# ───────────────────────────────────────────────────────────────────────────────
# COMPLAINT — negative product/service signals
# ───────────────────────────────────────────────────────────────────────────────

COMPLAINT_TRIGGERS_LATIN: set[str] = {
    # Tunisian — "I didn't like / it's bad"
    "ma 3jbtnich", "ma3jbtnich", "ma 3ajbtnich", "ma3ajbtnich",
    "ma 3jebnich", "ma3jebnich",
    "khayba", "khayb", "khaiba",
    "ma yswech", "ma yiswech", "yswech chay",
    "ghali", "ghali barcha", "ghalia barcha",
    "ghla", "ghali bezzef",
    # Moroccan
    "makayn walou", "makayn", "ma kayn",
    "khasra", "khasra l3wam", "khasra flouss",
    "rdi", "ma3jbnich",
    # French complaints
    "trop cher", "ça vaut pas", "ça ne vaut pas",
    "déçu", "decu", "déception", "deception",
    "n'aime pas", "j'aime pas", "j aime pas",
    "qualité moyenne", "mauvaise qualité",
    "arnaque", "arnaqué", "n'achetez pas",
    # English
    "overpriced", "too expensive", "rip off", "ripoff",
    "waste of money", "scam", "don't buy", "do not buy",
    "disappointed", "regret buying", "not worth",
    "bad quality", "poor quality", "cheap quality",
    # Universal negative-experience markers (only fire when product is referenced)
    "ma 3jebnich",
    "berra", "barra",  # "go away" — only when paired w/ brand mention
}

COMPLAINT_TRIGGERS_ARABIC: set[str] = {
    "ما عجبتنيش", "ما يسواش", "ما يسوا شيء",
    "خايبة", "خايب",
    "غالي", "غالي برشا", "غالية برشا",
    "خسارة", "خسارة الفلوس",
    "ما نحبهاش", "ما نحبش",
    "نصب", "نصابة",
}


# ───────────────────────────────────────────────────────────────────────────────
# TUFO — Top of Funnel (awareness / generic affinity, no buy signal)
# ───────────────────────────────────────────────────────────────────────────────
# Short positive affinity comments. Resolved as TUFO ONLY when no other category
# fires AND the comment is short + sentiment-positive.

TUFO_TRIGGERS_LATIN: set[str] = {
    # Tunisian/Darija affinity
    "behi", "bahi", "behiya", "behia",
    "mezyana", "mezyan", "zwina", "zwin", "zwine",
    "saaaa7", "sa77a", "sahit", "saheet", "saha",
    "bravo", "bravo bnti", "tbarkallah", "mabrouk", "mabruk",
    "mabrouuuk", "mabrouuk", "mbruk",
    "7lou", "7lwa", "hlou", "hlwa",
    # Religious affinity (extremely common in Maghreb)
    "machaallah", "mashaallah", "machallah", "mashallah", "ma cha allah",
    "tbarkallah 3lik", "tbarkallah aalik",
    # International affinity
    "nice", "wow", "love", "love it", "love this", "loved it", "loove", "looove",
    "amazing", "awesome", "perfect", "perfection", "stunning",
    "beautiful", "beauty", "beautyy", "beautyyy",
    "gorgeous", "iconic", "icon", "queen", "king", "goat",
    "princess", "princesse", "princesa",
    "cool", "lit", "fire", "slay", "slaying", "the banger", "banger",
    "magnifique", "splendide", "superbe", "j'adore", "j adore", "on adore",
    "adoree", "adoreee",
    "trop beau", "trop belle", "trop bien", "trop top", "tellement beau",
    "tellement belle", "toujours aussi belle", "toujours aussi beau",
    "belle", "beau",  # bare French — short admiration
    "génial", "genial", "incroyable", "fantastique",
    "❤", "❤️",
}

TUFO_TRIGGERS_ARABIC: set[str] = {
    "باهي", "باهية", "مزيانة", "مزيان", "زوينة", "زوين",
    "صحة", "صحيت", "صح", "صحى",
    "مبروك", "تبارك الله", "ما شاء الله", "ماشاء الله",
    "حلو", "حلوة", "روعة",
    "رائع", "جميل", "جميلة",
}


# ───────────────────────────────────────────────────────────────────────────────
# OFF_TOPIC — tag-spam, follow-back, generic promo, totally unrelated
# ───────────────────────────────────────────────────────────────────────────────

OFF_TOPIC_TRIGGERS_LATIN: set[str] = {
    "follow back", "f4f", "follow4follow", "follow for follow",
    "like for like", "l4l",
    "check my page", "check my profile", "visit my page",
    "follow me", "follow back please", "fb plz",
    "promo dm", "dm for promo", "earn money fast",
    "click my bio", "link in bio for promo",
    "instagram followers", "buy followers",
}


# ───────────────────────────────────────────────────────────────────────────────
# Aggregate maps — used by intent_rules.py
# ───────────────────────────────────────────────────────────────────────────────

LATIN_TRIGGERS_BY_STAGE: dict[str, set[str]] = {
    "BUFO": BUFO_TRIGGERS_LATIN,
    "complaint": COMPLAINT_TRIGGERS_LATIN,
    "MUFO": MUFO_TRIGGERS_LATIN,
    "TUFO": TUFO_TRIGGERS_LATIN,
    "off_topic": OFF_TOPIC_TRIGGERS_LATIN,
}

ARABIC_TRIGGERS_BY_STAGE: dict[str, set[str]] = {
    "BUFO": BUFO_TRIGGERS_ARABIC,
    "complaint": COMPLAINT_TRIGGERS_ARABIC,
    "MUFO": MUFO_TRIGGERS_ARABIC,
    "TUFO": TUFO_TRIGGERS_ARABIC,
}

# Priority order — first match wins on collisions.
STAGE_PRIORITY: tuple[str, ...] = ("BUFO", "complaint", "MUFO", "TUFO", "off_topic")

# Confidence floor per stage when matched by rules.
STAGE_BASE_CONFIDENCE: dict[str, float] = {
    "BUFO": 0.85,
    "complaint": 0.82,
    "MUFO": 0.80,
    "TUFO": 0.75,
    "off_topic": 0.95,
}
