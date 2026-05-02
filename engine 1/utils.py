"""
Engine 1 — Shared utilities
Helper functions and keyword dictionaries used by all collectors.
"""
import re
from datetime import datetime, timezone


# ─────────────────────────────────────────────
# SAFE DATA ACCESS
# ─────────────────────────────────────────────

def safe_get(data, *keys, default=None):
    """Safely traverse nested dicts/lists without raising KeyError/IndexError."""
    for key in keys:
        try:
            data = data[key]
        except (KeyError, TypeError, IndexError):
            return default
    return data


# ─────────────────────────────────────────────
# ENGAGEMENT MATH
# ─────────────────────────────────────────────

def compute_engagement_rate(avg_likes: float, avg_comments: float, followers: int) -> float:
    """Legacy channel-level ER: (avg_likes + avg_comments) / followers × 100.

    Preserved for callers that haven't migrated to `compute_engagement_rate_v2`.
    Has the well-known flaw that hidden likes silently push the rate to comments-only.
    """
    if not followers or followers <= 0:
        return 0.0
    return round(((avg_likes + avg_comments) / followers) * 100, 4)


def compute_engagement_rate_v2(posts: list, followers: int) -> tuple[float, str, int]:
    """Per-post averaged engagement rate, missing-data aware.

    For each parsed post:
      - numerator   = comments_count + (likes if likes_visible else 0)
      - denominator = views if views > 0 (video / reel)  else followers
      - ER_i        = numerator / denominator × 100
    Posts with denominator == 0 are skipped (no signal at all).

    Returns (rate, basis, n_observed):
      rate        — mean of ER_i, rounded to 4 decimals
      basis       — "likes+comments" if every contributing post had visible likes;
                    "comments_only" if zero contributing posts had visible likes;
                    "mixed" if some did and some didn't;
                    "no_signal" if no posts contributed.
      n_observed  — count of posts that contributed.

    The key property: a post that hides likes contributes only its comment signal —
    it is NOT silently treated as a 0-like post. That avoids the cascade where
    hidden-likes drags engagement_rate down, which then drags engagement_score down,
    which then raises fake_followers_ratio.
    """
    if not posts:
        return 0.0, "no_signal", 0

    rates: list[float] = []
    n_with_likes = 0
    n_observed = 0

    for post in posts:
        likes = max(0, getattr(post, "likes", 0) or 0)
        comments = max(0, getattr(post, "comments_count", 0) or 0)
        views = max(0, getattr(post, "views", 0) or 0)
        likes_visible = likes > 0  # IG returns 0 (or -1, clamped) when creator hides them

        numerator = comments + (likes if likes_visible else 0)
        denominator = views if views > 0 else followers
        if denominator <= 0:
            continue

        rates.append(numerator / denominator * 100)
        n_observed += 1
        if likes_visible:
            n_with_likes += 1

    if not rates:
        return 0.0, "no_signal", 0

    avg = round(sum(rates) / len(rates), 4)
    if n_with_likes == n_observed:
        basis = "likes+comments"
    elif n_with_likes == 0:
        basis = "comments_only"
    else:
        basis = "mixed"
    return avg, basis, n_observed


def classify_tier(followers: int) -> str:
    """Classify influencer tier based on follower count."""
    if followers < 1_000:
        return "nano"
    elif followers < 10_000:
        return "micro"
    elif followers < 100_000:
        return "mid"
    elif followers < 1_000_000:
        return "macro"
    else:
        return "mega"


def extract_hashtags(text: str) -> list[str]:
    """Extract hashtags from post caption text."""
    if not text:
        return []
    return re.findall(r"#(\w+)", text)


def timestamp_to_iso(ts) -> str:
    """Convert a Unix timestamp (int/float/str) to a UTC ISO 8601 string.

    Always emits a tz-aware string (`...+00:00`) so saved JSONs are
    interpretable on any host regardless of the dev box's local timezone.
    Earlier `fromtimestamp(ts).isoformat()` produced naive strings in the
    server's local tz — fine on UTC cloud, off-by-one on Tunis-time boxes.
    """
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()
    except (ValueError, TypeError, OSError):
        return ""


# ─────────────────────────────────────────────
# INDUSTRY KEYWORDS — North Africa focused
# ─────────────────────────────────────────────

INDUSTRY_KEYWORDS = {
    "fashion": [
        "fashion", "clothing", "apparel", "style", "wear", "shoes", "mode", "vetement",
        "vêtement", "robe", "hijab", "abaya", "foulard", "prêt-à-porter", "boutique"
    ],
    "food": [
        "food", "restaurant", "cafe", "café", "dining", "cuisine", "snack", "drink",
        "beverage", "nourriture", "manger", "pâtisserie", "traiteur", "livraison",
        "couscous", "tajine", "makloub", "fricassé"
    ],
    "telecom": [
        "telecom", "internet", "mobile", "network", "communication", "fibre",
        "forfait", "recharge", "4g", "5g",
        "ooredoo", "tunisie telecom", "orange", "inwi", "maroc telecom", "djezzy", "mobilis"
    ],
    "beauty": [
        "beauty", "cosmetics", "skincare", "makeup", "beauté", "soins", "maquillage",
        "parfum", "coiffure", "esthétique", "hammam"
    ],
    "travel": [
        "travel", "tourism", "hotel", "hôtel", "resort", "voyage", "tourisme",
        "séjour", "plage", "excursion", "riad"
    ],
    "tech": [
        "technology", "software", "hardware", "app", "tech", "gadget", "informatique",
        "développement", "startup", "numérique", "digital"
    ],
    "ecommerce": [
        "ecommerce", "e-commerce", "shop", "store", "boutique en ligne", "achat",
        "acheter", "vente", "mall", "marketplace", "livraison", "panier", "commande"
    ],
    "health": [
        "health", "santé", "médecin", "pharmacie", "clinic", "clinique", "bien-être",
        "fitness", "sport", "gym", "musculation"
    ],
    "education": [
        "education", "éducation", "formation", "cours", "université", "école",
        "apprentissage", "tutoring", "coaching", "certification"
    ],
    "real_estate": [
        "immobilier", "real estate", "appartement", "villa", "terrain", "location",
        "vente", "agence immobilière", "construction"
    ],
    "automotive": [
        "voiture", "automobile", "auto", "car", "concessionnaire", "location voiture",
        "pièces auto", "garage", "mécanique"
    ],
    "music": [
        "music", "musique", "موسيقى", "song", "songs", "أغنية", "اغنية", "chanson",
        "single", "album", "track", "ep", "lyrics", "paroles", "كلمات", "بيت شعر",
        "artist", "artiste", "فنان", "musician", "musicien", "مغني", "singer",
        "rapper", "rap", "راب", "hip-hop", "hiphop", "trap", "beat", "producer",
        "studio", "استوديو", "concert", "tournée", "tour", "live", "حفلة",
        "clip", "videoclip", "music video", "soundtrack", "ost", "remix", "cover",
        "spotify", "applemusic", "anghami", "deezer", "soundcloud", "newrelease",
        "outnow", "available", "stream",
    ],
    "sports": [
        "football", "soccer", "كرة القدم", "basketball", "basket", "tennis",
        "athlete", "athlète", "رياضي", "champion", "championship", "league",
        "training", "entrainement", "coach", "match", "stadium", "stade",
        "olympics", "olympique", "world cup", "coupe du monde", "kungfu", "judo",
        "boxing", "boxe", "ملاكمة", "running", "marathon", "cycling", "cyclisme",
    ],
    "comedy": [
        "comedy", "comédie", "كوميديا", "humor", "humour", "funny", "jokes",
        "blagues", "نكت", "stand-up", "standup", "sketch", "satire", "parody",
        "lol", "comedian", "comédien", "كوميدي",
    ],
    "art": [
        "art", "فن", "artist", "artiste", "painting", "peinture", "رسم",
        "drawing", "dessin", "illustration", "calligraphie", "calligraphy",
        "خط عربي", "sculpture", "design", "graphic", "graphisme", "creative",
        "exhibition", "exposition", "معرض", "gallery", "galerie",
    ],
}


# ─────────────────────────────────────────────
# BRAND TONE KEYWORDS
# ─────────────────────────────────────────────

TONE_KEYWORDS = {
    "luxury": [
        "premium", "exclusive", "luxury", "luxe", "haute", "elegant", "élégant",
        "prestige", "haut de gamme", "raffiné", "exception"
    ],
    "fun": [
        "fun", "exciting", "joy", "playful", "youth", "cool", "amusant", "jeune",
        "tendance", "vibes", "ambiance", "bonne humeur"
    ],
    "educational": [
        "learn", "discover", "guide", "how-to", "tips", "apprendre", "découvrir",
        "conseil", "astuce", "savoir", "tutoriel"
    ],
    "professional": [
        "corporate", "enterprise", "business", "b2b", "solutions", "professionnel",
        "entreprise", "service", "expertise", "partenaire"
    ],
    "affordable": [
        "prix", "promotion", "promo", "solde", "discount", "pas cher", "économique",
        "offre", "bon plan", "gratuit", "free"
    ],
}


# ─────────────────────────────────────────────
# SOCIAL LINK EXTRACTION
# ─────────────────────────────────────────────

# Non-handle path segments to skip when extracting handles from URLs
SKIP_PATH_SEGMENTS = frozenset([
    "p", "reel", "reels", "stories", "explore", "about", "share",
    "watch", "channel", "c", "shorts", "live", "results", "hashtag",
    "company", "in", "pub", "feed", "groups", "events", "pages",
    "profile.php", "sharer", "intent", "dialog",
])


def extract_handle_from_url(href: str, domain: str) -> str:
    """Extract a social media handle/page name from a URL."""
    try:
        clean = href.split("?")[0].split("#")[0].strip("/")
        parts = clean.split("/")
        for i, part in enumerate(parts):
            if domain in part and i + 1 < len(parts):
                handle = parts[i + 1].lstrip("@")
                if handle and handle.lower() not in SKIP_PATH_SEGMENTS:
                    return handle
    except Exception:
        pass
    return ""


# ─────────────────────────────────────────────
# COUNTRY DETECTION FROM URL/META
# ─────────────────────────────────────────────

# North-Africa ccTLD → ISO country code
TLD_COUNTRY_MAP = {
    "tn": "TN",
    "ma": "MA",
    "dz": "DZ",
    "ly": "LY",
    "eg": "EG",
    "fr": "FR",
}


def tld_to_country(url: str) -> str:
    """Return ISO country code from a website's top-level domain, or ''."""
    if not url:
        return ""
    try:
        host = url.split("://", 1)[-1].split("/", 1)[0].lower()
        # strip trailing port
        host = host.split(":", 1)[0]
        # strip leading "www."
        if host.startswith("www."):
            host = host[4:]
        tld = host.rsplit(".", 1)[-1] if "." in host else ""
        return TLD_COUNTRY_MAP.get(tld, "")
    except Exception:
        return ""


# Regex used to pull @mentions out of post captions for brand_collaborations.
MENTION_RE = re.compile(r"@([A-Za-z0-9_.]{2,30})")


def extract_mentions(text: str) -> list[str]:
    """Extract unique @-mentions from a caption. Returns ordered, deduped list."""
    if not text:
        return []
    seen = []
    for m in MENTION_RE.findall(text):
        h = m.lower().rstrip(".")
        if h and h not in seen:
            seen.append(h)
    return seen


# Multilingual sponsored-disclosure hashtag set. EN / FR / ES / AR transliterations.
# Matched against the lowercased caption text (with `#` retained for word-boundary safety).
SPONSORED_HASHTAGS = {
    "#ad", "#ads", "#sponsored", "#sponsor", "#sponsorship",
    "#partner", "#partnership", "#paidpartnership", "#paidpartner",
    "#advertisement", "#promo", "#promoted", "#collab", "#collaboration",
    "#partenariat", "#sponsorise", "#publicite", "#pub",
    "#patrocinado", "#anuncio",
    "#اعلان", "#إعلان", "#مدفوع", "#شراكة",
}


_HASHTAG_TOKEN_RE = re.compile(r"#[\w؀-ۿ]+", re.UNICODE)


def has_sponsored_hashtag(text: str) -> bool:
    """True if the caption contains a recognised sponsorship-disclosure hashtag.

    Tokenises the caption into hashtag tokens (`#word`, including Arabic
    letters) and checks each against the set. Substring matching would
    flag `#advertising` as `#ad`, `#sponsored_lol` as `#sponsored`, etc.
    """
    if not text:
        return False
    for tok in _HASHTAG_TOKEN_RE.findall(text):
        if tok.lower() in SPONSORED_HASHTAGS:
            return True
    return False


# ─────────────────────────────────────────────
# AUDIENCE INFERENCE — Content signals + Platform weighting
# ─────────────────────────────────────────────

# Hashtag → (age_range, gender_signal, weight)
# gender_signal: "male", "female", "all"
AUDIENCE_SIGNALS = {
    # Young male signals
    "gaming":      ("16-24", "male", 2),
    "esport":      ("16-24", "male", 2),
    "football":    ("16-30", "male", 1.5),
    "gym":         ("18-30", "male", 1.5),
    "musculation": ("18-30", "male", 1.5),
    "memes":       ("16-24", "all", 1),
    "ps5":         ("16-28", "male", 1.5),
    "tech":        ("18-35", "male", 1),
    "crypto":      ("20-35", "male", 1.5),
    # Young female signals
    "hijab":       ("18-35", "female", 2),
    "maquillage":  ("18-34", "female", 2),
    "makeup":      ("18-34", "female", 2),
    "beauté":      ("18-34", "female", 1.5),
    "beauty":      ("18-34", "female", 1.5),
    "skincare":    ("18-34", "female", 1.5),
    "mode":        ("18-34", "female", 1.5),
    "fashion":     ("18-34", "female", 1.5),
    "ootd":        ("18-28", "female", 1.5),
    # Family / older signals
    "famille":     ("25-45", "all", 1.5),
    "family":      ("25-45", "all", 1.5),
    "bébé":        ("25-40", "female", 1.5),
    "baby":        ("25-40", "female", 1.5),
    "parents":     ("28-45", "all", 1.5),
    "maison":      ("25-45", "all", 1),
    "immobilier":  ("28-50", "all", 1),
    # Young broad signals
    "fun":         ("16-28", "all", 0.5),
    "trending":    ("16-28", "all", 0.5),
    "viral":       ("16-25", "all", 0.5),
    "challenge":   ("16-25", "all", 1),
    "dance":       ("16-25", "all", 1),
    "étudiant":    ("18-25", "all", 1.5),
    "university":  ("18-25", "all", 1.5),
    # Professional / older
    "business":    ("25-45", "all", 1),
    "entrepreneur": ("25-40", "all", 1),
    "b2b":         ("28-50", "all", 1.5),
    "corporate":   ("30-50", "all", 1),
    "professionnel": ("28-45", "all", 1),
    # Food — broad appeal
    "food":        ("18-40", "all", 0.5),
    "cuisine":     ("20-45", "all", 0.5),
    "restaurant":  ("20-40", "all", 0.5),
    "recette":     ("22-45", "female", 0.8),
    # Cultural — Ramadan, Eid, etc.
    "ramadan":     ("18-50", "all", 0.5),
    "عيد":         ("18-50", "all", 0.5),
}

# Platform → (age_center, age_spread) for weighting
PLATFORM_AGE_PROFILE = {
    "tiktok":    (22, 8),   # center=22, spread=±8 → 14-30
    "instagram": (26, 10),  # center=26, spread=±10 → 16-36
    "facebook":  (35, 12),  # center=35, spread=±12 → 23-47
    "youtube":   (28, 14),  # center=28, spread=±14 → 14-42
    "linkedin":  (38, 10),  # center=38, spread=±10 → 28-48
}


def infer_audience(
    hashtags: list[str],
    platforms: list[str],
    industry: str = "",
) -> dict:
    """
    Infer target_audience_age and target_audience_gender from
    hashtag content signals + platform demographics.

    Returns:
        {"age": "18-34", "gender": "all", "confidence": "medium"}
    """
    age_min_votes = []
    age_max_votes = []
    gender_votes = {"male": 0.0, "female": 0.0, "all": 0.0}

    # ── Step 1: Hashtag signals (the only TRUE creator-specific signal) ──
    for tag in hashtags:
        tag_lower = tag.lower()
        if tag_lower in AUDIENCE_SIGNALS:
            age_range, gender, weight = AUDIENCE_SIGNALS[tag_lower]
            lo, hi = age_range.split("-")
            age_min_votes.append((int(lo), weight))
            age_max_votes.append((int(hi), weight))
            gender_votes[gender] += weight
    hashtag_signal_count = len(age_min_votes)  # snapshot before platform priors

    # ── Step 2: Platform weighting (default prior — same for every TT/IG creator) ──
    for platform in platforms:
        p = platform.lower()
        if p in PLATFORM_AGE_PROFILE:
            center, spread = PLATFORM_AGE_PROFILE[p]
            age_min_votes.append((center - spread, 0.8))
            age_max_votes.append((center + spread, 0.8))

    # ── Step 3: Industry fallback ──
    INDUSTRY_DEFAULTS = {
        "telecom":     ("18-45", "all"),
        "fashion":     ("18-34", "female"),
        "beauty":      ("18-34", "female"),
        "food":        ("18-45", "all"),
        "tech":        ("18-35", "male"),
        "ecommerce":   ("18-40", "all"),
        "health":      ("20-40", "all"),
        "education":   ("18-30", "all"),
        "real_estate": ("25-50", "all"),
        "automotive":  ("22-45", "male"),
        "travel":      ("22-40", "all"),
    }

    # No hashtag signal AND no industry override AND nothing else specific
    # to this creator → admit we don't know. Platform priors alone aren't
    # creator-specific signal — they'd produce the same answer for every
    # IG/TT creator. The frontend already shows "Insufficient signal" on
    # an empty audience dict; that's the honest move.
    if hashtag_signal_count == 0 and industry not in INDUSTRY_DEFAULTS:
        return {
            "age": "",
            "gender": "all",
            "confidence": "low",
            "no_signal": True,
        }

    if hashtag_signal_count == 0 and industry in INDUSTRY_DEFAULTS:
        fallback_age, fallback_gender = INDUSTRY_DEFAULTS[industry]
        return {
            "age": fallback_age,
            "gender": fallback_gender,
            "confidence": "low",
            "no_signal": False,  # industry default is still some signal
        }

    # ── Step 4: Weighted average ──
    total_min_w = sum(w for _, w in age_min_votes)
    total_max_w = sum(w for _, w in age_max_votes)
    avg_min = round(sum(v * w for v, w in age_min_votes) / total_min_w)
    avg_max = round(sum(v * w for v, w in age_max_votes) / total_max_w)

    # Snap to standard ranges
    avg_min = max(13, (avg_min // 2) * 2)  # round down to even
    avg_max = min(65, ((avg_max + 4) // 5) * 5)  # round up to nearest 5

    # Gender: pick the dominant signal
    total_gender_w = sum(gender_votes.values())
    if total_gender_w == 0:
        gender = "all"
    else:
        male_pct = gender_votes["male"] / total_gender_w
        female_pct = gender_votes["female"] / total_gender_w
        if male_pct > 0.55:
            gender = "male"
        elif female_pct > 0.55:
            gender = "female"
        else:
            gender = "all"

    # Confidence
    n_signals = len(age_min_votes)
    confidence = "high" if n_signals >= 5 else ("medium" if n_signals >= 2 else "low")

    return {
        "age": f"{avg_min}-{avg_max}",
        "gender": gender,
        "confidence": confidence,
        "no_signal": False,
    }


# ─────────────────────────────────────────────
# INFLUENCER-SIDE ENRICHMENT — heuristics for fields
# the EnsembleData API doesn't expose directly
# ─────────────────────────────────────────────

# Major North African cities → ISO country code.
# Used to lift country/city out of an influencer's bio.
NORTH_AFRICAN_CITIES = {
    # Tunisia
    "tunis": ("TN", "Tunis"), "sfax": ("TN", "Sfax"), "sousse": ("TN", "Sousse"),
    "kairouan": ("TN", "Kairouan"), "bizerte": ("TN", "Bizerte"),
    "gabes": ("TN", "Gabès"), "gabès": ("TN", "Gabès"),
    "ariana": ("TN", "Ariana"), "monastir": ("TN", "Monastir"),
    "nabeul": ("TN", "Nabeul"), "hammamet": ("TN", "Hammamet"),
    "djerba": ("TN", "Djerba"), "tozeur": ("TN", "Tozeur"),
    # Morocco
    "casablanca": ("MA", "Casablanca"), "rabat": ("MA", "Rabat"),
    "marrakech": ("MA", "Marrakech"), "fes": ("MA", "Fès"), "fès": ("MA", "Fès"),
    "tangier": ("MA", "Tangier"), "tanger": ("MA", "Tangier"),
    "agadir": ("MA", "Agadir"), "meknes": ("MA", "Meknès"), "meknès": ("MA", "Meknès"),
    "oujda": ("MA", "Oujda"), "kenitra": ("MA", "Kénitra"),
    # Algeria
    "algiers": ("DZ", "Algiers"), "alger": ("DZ", "Algiers"),
    "oran": ("DZ", "Oran"), "constantine": ("DZ", "Constantine"),
    "annaba": ("DZ", "Annaba"), "blida": ("DZ", "Blida"),
    "setif": ("DZ", "Sétif"), "sétif": ("DZ", "Sétif"),
    "batna": ("DZ", "Batna"), "tlemcen": ("DZ", "Tlemcen"),
    # Libya
    "tripoli": ("LY", "Tripoli"), "benghazi": ("LY", "Benghazi"),
    "misrata": ("LY", "Misrata"), "sabha": ("LY", "Sabha"),
    # Egypt (sometimes overlaps creator scope)
    "cairo": ("EG", "Cairo"), "alexandria": ("EG", "Alexandria"),
}

# Country-name tokens that may appear in bio or hashtags.
COUNTRY_NAME_HINTS = {
    "tunisia": "TN", "tunisie": "TN", "تونس": "TN", "tunisian": "TN",
    "morocco": "MA", "maroc": "MA", "المغرب": "MA", "moroccan": "MA",
    "algeria": "DZ", "algerie": "DZ", "algérie": "DZ", "الجزائر": "DZ", "algerian": "DZ",
    "libya": "LY", "libye": "LY", "ليبيا": "LY", "libyan": "LY",
    "egypt": "EG", "egypte": "EG", "égypte": "EG", "مصر": "EG",
}

# Telecom / brand tokens that strongly imply a country (already in INDUSTRY_KEYWORDS,
# but pulled out here for direct country mapping).
COUNTRY_BRAND_HINTS = {
    # Tunisia
    "tunisietelecom": "TN", "ooredootn": "TN", "ooredootunisie": "TN", "topnet": "TN",
    "delice_danone_tn": "TN", "delicedanone": "TN", "danone_tn": "TN",
    "biat.tn": "TN", "biat_tn": "TN", "biat": "TN",
    "carrefourtunisie": "TN", "carrefour_tn": "TN",
    "monoprix_tunisie": "TN", "monoprixtn": "TN",
    "tunisair": "TN", "lostella_tn": "TN",
    # Morocco
    "marocostelecom": "MA", "marocotelecom": "MA", "inwi": "MA", "orangemaroc": "MA",
    "royalairmaroc": "MA", "ramexperience": "MA", "marjane": "MA",
    # Algeria
    "djezzy": "DZ", "mobilis": "DZ", "ooredoodz": "DZ",
    # Libya
    "almadar": "LY", "libyanatelecom": "LY",
}

# Phone-prefix tokens — strong country signals when present in bio.
PHONE_COUNTRY_HINTS = {
    "+216": "TN",  # Tunisia
    "+212": "MA",  # Morocco
    "+213": "DZ",  # Algeria
    "+218": "LY",  # Libya
    "+20":  "EG",  # Egypt
}
_PHONE_RE = re.compile(r"\+\d{1,3}")

# Currency tokens — only multi-letter codes to avoid `dt`/`dh` false-matches.
CURRENCY_COUNTRY_HINTS = {
    "tnd": "TN",
    "mad": "MA",
    "dzd": "DZ",
    "lyd": "LY",
    "egp": "EG",
}

# Brand handles that strongly imply a content niche. Used as a high-confidence
# signal in `infer_niche` — a creator who tags @yslbeauty + @givenchybeauty is
# a beauty creator regardless of bio wording.
BRAND_NICHE_HINTS = {
    # Beauty
    "yslbeauty": "beauty", "givenchybeauty": "beauty", "narscosmetics": "beauty",
    "fenty": "beauty", "fentybeauty": "beauty", "lancomeofficial": "beauty",
    "lancome": "beauty", "diorbeauty": "beauty", "chanelofficial": "beauty",
    "maccosmetics": "beauty", "urban_decay": "beauty", "nyxcosmetics": "beauty",
    "sephora": "beauty", "sephorafrance": "beauty", "makeupforever": "beauty",
    "huda_beauty": "beauty", "thebalm_cosmetics": "beauty",
    # Fashion
    "zara": "fashion", "hm": "fashion", "mango": "fashion", "bershka": "fashion",
    "pullandbear": "fashion", "gucci": "fashion", "prada": "fashion",
    "louisvuitton": "fashion", "hermes": "fashion", "balmain": "fashion",
    "dior": "fashion", "chanel": "fashion", "burberry": "fashion",
    "celine": "fashion", "givenchy": "fashion", "saintlaurent": "fashion",
    # Food / FMCG
    "starbucks": "food", "cocacola": "food", "coca_cola": "food", "pepsi": "food",
    "mcdonalds": "food", "kfc": "food", "pizzahut": "food", "dominos": "food",
    "delice_danone_tn": "food", "danone": "food", "nestle": "food",
    # Telecom
    "ooredoo": "telecom", "ooredootunisie": "telecom", "tunisietelecom": "telecom",
    "orange": "telecom", "inwi": "telecom", "djezzy": "telecom", "mobilis": "telecom",
    # Tech
    "apple": "tech", "samsung": "tech", "google": "tech", "microsoft": "tech",
    "xiaomi": "tech", "huawei": "tech", "oneplus": "tech",
    # Music
    "spotify": "music", "applemusic": "music", "anghami": "music",
    "deezer": "music", "soundcloud": "music", "universalmusic": "music",
    "sonymusic": "music",
    # Sports / fitness
    "nike": "sports", "adidas": "sports", "puma": "sports", "underarmour": "sports",
    "decathlon": "sports",
    # Auto
    "bmw": "automotive", "mercedesbenz": "automotive", "audi": "automotive",
    "porsche": "automotive", "ferrari": "automotive",
    # Travel
    "tunisair": "travel", "royalairmaroc": "travel", "airbnb": "travel",
    "booking": "travel", "hilton": "travel", "marriott": "travel",
}

# Engagement rate bands by tier — (suspect_below, healthy_min) percentages.
# Sources: averaged from public industry posts (Influencer Marketing Hub, HypeAuditor reports).
EXPECTED_ENGAGEMENT_BANDS = {
    "nano":  (2.0, 7.0),
    "micro": (1.5, 4.0),
    "mid":   (1.0, 2.5),
    "macro": (0.5, 1.8),
    "mega":  (0.2, 1.2),
}

# Common Darija markers — presence => content is Moroccan/Tunisian/Algerian dialect,
# not Modern Standard Arabic. Used for per-post language tagging.
DARIJA_MARKERS = {
    "بزاف", "كيفاش", "شنوا", "شنو", "شني", "نحب", "مزيان", "باراكا", "بصح",
    "وش", "علاش", "فاش", "درت", "نمشي", "كاين", "ماشي", "هاد", "هادي",
    "صاحبي", "خويا", "عاد", "غدا", "واخا", "زربة",
}

# Word-boundary-anchored regex so a marker like "هاد" doesn't false-match inside
# an unrelated MSA token. \b works correctly against Arabic letters in UNICODE mode.
_DARIJA_MARKER_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(m) for m in DARIJA_MARKERS) + r")\b",
    flags=re.UNICODE,
)

# Lightweight French stopwords for language detection (no extra dep).
FRENCH_STOPWORDS = {
    "le", "la", "les", "un", "une", "des", "et", "ou", "mais", "je", "tu",
    "il", "elle", "nous", "vous", "ils", "elles", "ce", "cette", "ces",
    "pour", "avec", "sans", "dans", "sur", "sous", "aux", "du", "de",
    "très", "trop", "bien", "plus", "moins", "aussi", "encore", "déjà",
    "merci", "bonjour", "salut", "s'il", "vous", "plaît", "voilà",
}

# ─────────────────────────────────────────────
# AUDIENCE-SIDE GENDER INFERENCE — name dictionary
# Tunisia-focused. Lower-case, no diacritics. Substring-matched against
# tokens extracted from a commenter's handle (username split on _ . digits).
# ─────────────────────────────────────────────

MALE_NAMES = frozenset({
    # Arabic / Tunisian male
    "mohamed", "mohammed", "med", "ahmed", "ahmad", "ali", "omar", "hamza",
    "youssef", "yousef", "yassine", "yassin", "yacine", "karim", "sami",
    "walid", "marouane", "marwen", "marwan", "achraf", "achref", "ashraf",
    "anis", "anas", "malek", "rami", "bassem", "slim", "nizar", "hedi",
    "riadh", "sofiene", "sofien", "nidhal", "salah", "fares", "ayoub",
    "taher", "raed", "ramzi", "mehdi", "oussema", "bilel", "bilal", "wael",
    "amir", "ayman", "anouar", "mounir", "nabil", "kacem", "faris",
    "ihab", "naoufel", "naoufal", "hatem", "fethi", "nasser", "nassim",
    "amin", "amine", "sahbi", "ghassen", "ghassan", "ismail", "ismael",
    "hassen", "hassan", "hosni", "houssem", "issam", "iyed", "kamel",
    "kheireddine", "khalil", "lassad", "lotfi", "majd", "moez", "mokhtar",
    "moncef", "morad", "mourad", "moetez", "moetaz", "nader", "rabie",
    "raed", "rafik", "rafic", "ridha", "saif", "sayf", "selim", "skander",
    "souhail", "souheil", "tarek", "tarik", "yahya", "zied", "ziyad",
    "abdallah", "abdelaziz", "abderrahmen", "abderrahmane", "adel",
    "akram", "amjed", "amjad", "atef", "azer", "aziz", "badis",
    # French / European male
    "pierre", "jean", "paul", "marc", "antoine", "julien", "alexandre",
    "francois", "nicolas", "pascal", "vincent", "eric", "laurent",
    "michel", "philippe", "christophe", "frederic", "david", "thomas",
    "sebastien", "thierry", "olivier", "stephane", "louis", "victor",
    "lucas", "hugo", "leo", "ethan", "raphael", "arthur", "nathan",
    # English / common
    "john", "james", "michael", "william", "richard", "robert", "daniel",
    "andrew", "ryan", "kevin", "brian", "mark", "alex", "chris",
})

FEMALE_NAMES = frozenset({
    # Arabic / Tunisian female
    "fatma", "fatima", "sarah", "sara", "nour", "noor", "sirine", "syrine",
    "nesrine", "nasrin", "asma", "esma", "maroua", "marwa", "dorra", "dora",
    "salma", "ines", "ynes", "imen", "iman", "hela", "hayet", "hayet",
    "nadia", "sonia", "leila", "soumaya", "soulef", "raounia", "raouia",
    "aida", "mouna", "monia", "samira", "samia", "ikram", "ikbal", "lina",
    "mariem", "meriem", "myriam", "manel", "manar", "najwa", "halima",
    "maissa", "maissa", "amira", "asra", "amani", "amal", "amel", "asrar",
    "aya", "ayet", "aziza", "basma", "boutheina", "chaima", "chayma",
    "cherifa", "cyrine", "donia", "doniya", "douaa", "elaa", "elhem",
    "emira", "emna", "eya", "feryel", "feriel", "ferielle", "ghada",
    "ghofrane", "habiba", "hadil", "hajer", "hanane", "hanen", "hanin",
    "hayfa", "hela", "hend", "hiba", "houda", "ichrak", "imed", "imen",
    "ines", "intissar", "islem", "jamila", "jihen", "jihene", "joumana",
    "kawther", "kenza", "khadija", "khaoula", "khouloud", "kmar", "lamia",
    "leila", "lilia", "lobna", "loubna", "ludmila", "maha", "maissa",
    "majda", "malek", "manar", "maram", "marwa", "maya", "mayssa",
    "miriam", "molka", "mouna", "naima", "nesrine", "nihel", "nojoud",
    "nourhen", "nouha", "olfa", "oumayma", "rahma", "rania", "raoua",
    "rim", "rima", "roua", "rouaa", "saba", "safa", "saida", "samah",
    "sandra", "sana", "selma", "sihem", "siwar", "syrine", "wafa",
    "warda", "yasmine", "yosra", "zahra", "zeineb", "zineb", "zaineb",
    # French / European female
    "marie", "sophie", "julie", "isabelle", "camille", "claire", "laure",
    "anne", "christelle", "nathalie", "valerie", "sylvie", "jeanne",
    "helene", "sandrine", "virginie", "caroline", "celine", "emilie",
    "elena", "emma", "lea", "chloe", "lola", "manon", "lucie", "sarah",
    "alice", "louise", "ella", "mia", "rose",
    # English / common
    "jessica", "ashley", "amanda", "jennifer", "michelle", "lisa", "mary",
    "linda", "patricia", "barbara", "elizabeth", "susan", "karen", "donna",
})

# Tokens that aren't names but show up frequently in usernames; skip them.
_NAME_TOKEN_SKIP = frozenset({
    "official", "store", "shop", "page", "tv", "fan", "fans", "the", "real",
    "iam", "im", "its", "mr", "mrs", "ms", "miss", "dr", "engineer", "ing",
    "tn", "tun", "tunisie", "tunisia", "ma", "dz", "official_", "officiel",
    "blog", "blogger", "art", "fit", "studio", "design", "music", "photo",
})


def _extract_name_tokens(username: str) -> list[str]:
    """Split a handle on `_`, `.`, and digit boundaries into candidate tokens."""
    if not username:
        return []
    s = username.lower().lstrip("@")
    # Replace separators with spaces, then split.
    out: list[str] = []
    cur = ""
    for ch in s:
        if ch.isalpha():
            cur += ch
        else:
            if cur:
                out.append(cur)
                cur = ""
    if cur:
        out.append(cur)
    return [t for t in out if len(t) >= 3 and t not in _NAME_TOKEN_SKIP]


def infer_gender_from_authors(comments: list) -> dict:
    """Vote on audience gender from comment-author handles.

    Returns {"male": float, "female": float, "n_named": int}.
    `male + female == 1.0` when at least one named comment was seen,
    else both keys are 0.0 and `n_named == 0`.
    """
    male = 0
    female = 0
    seen_authors: set[str] = set()
    for c in (comments or []):
        author = (getattr(c, "author", "") or "").strip().lower()
        if not author or author in seen_authors:
            continue
        seen_authors.add(author)
        for tok in _extract_name_tokens(author):
            if tok in MALE_NAMES:
                male += 1
                break
            if tok in FEMALE_NAMES:
                female += 1
                break
    n_named = male + female
    if n_named == 0:
        return {"male": 0.0, "female": 0.0, "n_named": 0}
    return {
        "male": round(male / n_named, 3),
        "female": round(female / n_named, 3),
        "n_named": n_named,
    }


# Generic / low-effort comment text — used for fake-follower comment-quality signal.
# Multilingual: TN/MA creators get heavy French + Darija + Arabic comments, so an
# English-only set under-counted bot-flavoured engagement.
LOW_QUALITY_COMMENTS = {
    # English
    "nice", "wow", "cool", "ok", "okay", "good", "great", "love", "perfect",
    "awesome", "amazing", "yes", "yeah", "sure", "lol", "haha", "hi",
    "hey", "hello", "first", "1st", "best", "top", "fire",
    # French
    "super", "trop", "top", "génial", "genial", "merci", "bravo", "magnifique",
    "magnifik", "joli", "belle", "beau", "wow", "stylé", "style", "parfait",
    "ouais", "ouai", "oui", "non", "salut", "bisous", "coucou",
    # Arabic / Darija (MSA + dialect)
    "حلو", "روعة", "جميل", "جميلة", "ممتاز", "رائع", "شكرا", "تبارك الله",
    "ماشاء الله", "مبروك", "الله يبارك", "يا سلام", "حبيبي", "حبيبتي",
    "عسل", "قمر", "زين", "زينة", "كاين", "هايل", "تحفة", "صحة",
    # Arabizi (Latin-typed Arabic) common in TN/MA
    "ya7la", "yi7la", "9amar", "3assal", "sa77a", "sahha", "mabrouk",
    "tbark", "mashallah", "mch", "wallah",
    # Pure-emoji noise
    "❤", "🔥", "👍", "👌", "😍", "💯", "👏", "🙌", "❤️", "♥", "💖", "💕",
    "🌹", "🌟", "⭐", "✨", "💫", "🥰", "😘", "😻", "🤩",
}


# ─────────────────────────────────────────────
# NICHE INFERENCE
# ─────────────────────────────────────────────

def infer_niche(
    bio: str,
    hashtags: list[str],
    captions: list[str] | None = None,
    brand_collaborations: list[str] | None = None,
) -> str:
    """Pick the most likely niche by scoring four signals:
        bio match           ×1
        caption match       ×1
        hashtag match       ×2  (creator-curated, intentional)
        brand-collab match  ×3  (a creator who tags @yslbeauty IS in beauty)

    Returns "" when the top score is below the confidence threshold (3) — better
    to admit "unknown" than to invent a niche from one stray bio keyword.
    """
    if not bio and not hashtags and not captions and not brand_collaborations:
        return ""
    bio_blob = (bio or "").lower()
    tag_blob = " ".join(t.lower() for t in (hashtags or []))
    caption_blob = " ".join((c or "").lower() for c in (captions or []))

    scores: dict[str, float] = {}

    # 1. Keyword scoring across bio + hashtags + captions.
    for industry, keywords in INDUSTRY_KEYWORDS.items():
        hits = 0.0
        for kw in keywords:
            kw_l = kw.lower()
            if kw_l in tag_blob:
                hits += 2
            if kw_l in bio_blob:
                hits += 1
            if kw_l in caption_blob:
                hits += 1
        if hits:
            scores[industry] = scores.get(industry, 0.0) + hits

    # 2. Brand-collab signal — much stronger than keyword matches.
    for handle in (brand_collaborations or []):
        h = handle.lower().lstrip("@").rstrip(".")
        niche = BRAND_NICHE_HINTS.get(h)
        if niche:
            scores[niche] = scores.get(niche, 0.0) + 3.0

    if not scores:
        return ""

    top_niche, top_score = max(scores.items(), key=lambda x: x[1])
    # Confidence threshold — refuse to commit on a single weak match.
    if top_score < 3:
        return ""
    return top_niche


# ─────────────────────────────────────────────
# LOCATION INFERENCE
# ─────────────────────────────────────────────

def infer_location(
    bio: str,
    hashtags: list[str],
    captions: list[str] | None = None,
    mentions: list[str] | None = None,
) -> tuple[str, str]:
    """Best-effort (country_iso, city) extraction.

    Resolution order, strongest signal first:
      1. Phone prefix (+216 / +212 / …) in bio or any caption — near-certain
      2. Country brand handle in @mentions (e.g. @ooredootunisie → TN)
      3. Direct city name in bio → city + country
      4. Country name token in bio
      5. Country brand/telecom token in hashtags or captions
      6. Currency code (TND / MAD / DZD / LYD) in bio or captions
      7. City in @mentions (e.g. @foiresousse → Sousse)
      8. City name in any caption
      9. Country name in any hashtag/caption
    Returns ("", "") if nothing matches.
    """
    sources: list[str] = []
    if bio:
        sources.append(bio.lower())
    if hashtags:
        sources.extend(t.lower().strip("#") for t in hashtags)
    if captions:
        sources.extend(c.lower() for c in captions if c)

    bio_l = (bio or "").lower()
    captions_blob = " ".join((c or "").lower() for c in (captions or []))

    # 1. Phone prefix — extremely strong signal, no false positives in practice.
    phone_blob = bio_l + " " + captions_blob
    for prefix in _PHONE_RE.findall(phone_blob):
        country = PHONE_COUNTRY_HINTS.get(prefix)
        if country:
            # Try to also pin a city from bio if available.
            for city_token, (c_country, city_name) in NORTH_AFRICAN_CITIES.items():
                if c_country == country and re.search(
                    rf"\b{re.escape(city_token)}\b", bio_l
                ):
                    return country, city_name
            return country, ""

    # 2. Country brand handle in @mentions — independent strong signal.
    if mentions:
        for handle in mentions:
            h = handle.lower().lstrip("@").rstrip(".")
            country = COUNTRY_BRAND_HINTS.get(h)
            if country:
                return country, ""

    # 3. City in bio.
    for city_token, (country, city_name) in NORTH_AFRICAN_CITIES.items():
        if re.search(rf"\b{re.escape(city_token)}\b", bio_l):
            return country, city_name

    # 4. Country name in bio.
    for hint, country in COUNTRY_NAME_HINTS.items():
        if hint in bio_l:
            return country, ""

    # 5. Brand/telecom token in hashtags or captions.
    for token in sources:
        if token in COUNTRY_BRAND_HINTS:
            return COUNTRY_BRAND_HINTS[token], ""

    # 6. Currency code anywhere in bio or captions.
    full_text = bio_l + " " + captions_blob
    for code, country in CURRENCY_COUNTRY_HINTS.items():
        if re.search(rf"\b{re.escape(code)}\b", full_text):
            return country, ""

    # 7. City in @mentions (e.g. @foiresousse contains "sousse").
    if mentions:
        for handle in mentions:
            handle_l = handle.lower()
            for city_token, (country, city_name) in NORTH_AFRICAN_CITIES.items():
                if city_token in handle_l:
                    return country, city_name

    # 8. City in captions.
    if captions:
        joined = " ".join(c.lower() for c in captions if c)
        for city_token, (country, city_name) in NORTH_AFRICAN_CITIES.items():
            if re.search(rf"\b{re.escape(city_token)}\b", joined):
                return country, city_name

    # 9. Country name anywhere in hashtags/captions.
    full_blob = " ".join(sources)
    for hint, country in COUNTRY_NAME_HINTS.items():
        if hint in full_blob:
            return country, ""

    return "", ""


# ─────────────────────────────────────────────
# AGE / GENDER SPLIT — convert range string to a bucket distribution
# ─────────────────────────────────────────────

# Standard age buckets used by Engine 3 / Engine 4.
AGE_BUCKETS = ["13-17", "18-24", "25-34", "35-44", "45-54", "55+"]
_BUCKET_RANGES = [(13, 17), (18, 24), (25, 34), (35, 44), (45, 54), (55, 80)]


def split_age_range_to_buckets(age_range: str, confidence: str = "medium") -> dict:
    """Convert a single age range string ("18-34") into a probability split
    across standard buckets. Higher confidence → tighter mass on the input
    range; low confidence → softer spread.

    Empty range string → empty dict (caller signalled "no signal at all"
    via `infer_audience(...)["no_signal"]`). Engine 4 will then skip the
    audience-age cosine dimension instead of matching against noise.
    """
    if not age_range or "-" not in age_range:
        return {}
    try:
        lo, hi = (int(x) for x in age_range.split("-", 1))
    except ValueError:
        return {b: round(1.0 / len(AGE_BUCKETS), 3) for b in AGE_BUCKETS}

    # Mass to leak outside the inferred range, varies with confidence.
    leak = {"high": 0.10, "medium": 0.20, "low": 0.35}.get(confidence, 0.20)

    raw: dict[str, float] = {}
    for label, (b_lo, b_hi) in zip(AGE_BUCKETS, _BUCKET_RANGES):
        # Overlap between [lo, hi] and the bucket.
        ovl = max(0, min(hi, b_hi) - max(lo, b_lo) + 1)
        bucket_size = b_hi - b_lo + 1
        raw[label] = ovl / bucket_size  # 0..1, fraction of bucket inside range

    in_total = sum(raw.values()) or 1.0
    # Normalize the in-range mass to (1 - leak); spread leak uniformly outside.
    out_buckets = [b for b, v in raw.items() if v == 0]
    out_share = (leak / len(out_buckets)) if out_buckets else 0.0
    in_scale = (1.0 - leak) / in_total if out_buckets else 1.0 / in_total

    split = {
        b: round(v * in_scale if v > 0 else out_share, 3)
        for b, v in raw.items()
    }
    # Re-normalise to handle rounding drift.
    s = sum(split.values()) or 1.0
    return {b: round(v / s, 3) for b, v in split.items()}


def gender_signal_to_split(gender: str, confidence: str = "medium") -> dict:
    """Convert a gender label ('male'|'female'|'all') to a probability split.
    Confidence controls how strongly the dominant gender is weighted.

    Empty `gender` → empty dict (caller signalled "no signal at all").
    """
    if not gender:
        return {}
    skew = {"high": 0.80, "medium": 0.70, "low": 0.60}.get(confidence, 0.70)
    if gender == "male":
        return {"male": round(skew, 2), "female": round(1 - skew, 2)}
    if gender == "female":
        return {"female": round(skew, 2), "male": round(1 - skew, 2)}
    return {"male": 0.5, "female": 0.5}


def derive_audience_gender_split(
    hashtag_gender: str,
    confidence: str,
    comments: list | None = None,
) -> dict:
    """Blend the hashtag-derived gender signal with audience-side
    comment-author name inference.

    Hashtag-derived gender ('male'|'female'|'all') reflects the *creator's*
    posting choices. Comment-author names reflect the *audience* — the
    classic male-fitness-creator-with-female-audience case is only catchable
    here. We weight comments up to 60% / hashtags 40% when we have ≥10
    named commenters; less when we have fewer; if we have zero named
    commenters we fall back to the pure hashtag-derived split.

    Returns a {"male": p, "female": 1-p} dict, or {} when no signal at all.
    """
    hashtag_split = gender_signal_to_split(hashtag_gender, confidence)
    if not comments:
        return hashtag_split

    author_signal = infer_gender_from_authors(comments)
    n = author_signal["n_named"]
    if n == 0:
        return hashtag_split

    # Author weight scales 0% → 60% as named-commenter count goes 0 → 10+.
    author_weight = min(0.6, 0.06 * n)
    hashtag_weight = 1.0 - author_weight

    if not hashtag_split:
        return {
            "male":   round(author_signal["male"], 2),
            "female": round(author_signal["female"], 2),
        }

    male = (
        hashtag_weight * hashtag_split.get("male", 0.5)
        + author_weight * author_signal["male"]
    )
    female = 1.0 - male
    return {"male": round(male, 2), "female": round(female, 2)}


# ─────────────────────────────────────────────
# FAKE FOLLOWER HEURISTIC
# ─────────────────────────────────────────────

def expected_engagement_band(followers: int) -> tuple[float, float]:
    """Return (suspect_below_pct, healthy_min_pct) for a follower count."""
    tier = classify_tier(followers)
    return EXPECTED_ENGAGEMENT_BANDS.get(tier, (1.0, 3.0))


def comment_quality_score(comments: list) -> float:
    """Return the ratio (0.0–1.0) of LOW-quality comments in the list.
    Low-quality = empty, ≤3 chars, single emoji, or in LOW_QUALITY_COMMENTS.
    Higher ratio = more likely fake/bot engagement.

    `comments` is a list of objects with a `.text` attribute (Comment dataclass)."""
    if not comments:
        return 0.0
    low = 0
    for c in comments:
        text = (getattr(c, "text", "") or "").strip().lower()
        if not text or len(text) <= 3:
            low += 1
            continue
        # Strip simple emoji/punctuation noise.
        stripped = re.sub(r"[\W_]+", "", text, flags=re.UNICODE)
        if not stripped:
            low += 1
            continue
        if text in LOW_QUALITY_COMMENTS or stripped in LOW_QUALITY_COMMENTS:
            low += 1
    return round(low / len(comments), 3)


def infer_fake_follower_ratio(
    followers: int,
    following: int,
    engagement_rate: float,
    comments: list,
    bio: str = "",
    engagement_rate_basis: str = "",
) -> float:
    """Heuristic 0.0–1.0 estimate of fake / inactive follower share. Higher
    = more suspect. Four signals (engagement-vs-tier-band 40%, ratio 20%,
    comment quality 30%, bio quality 10%), each computed independently and
    blended.

    Missing-at-random handling:
      - `engagement_rate_basis == "comments_only"` → engagement signal is
        unreliable (likes hidden across every post), drop it and renormalise.
      - No comments observed at all → comment-quality signal carries no
        information, drop it and renormalise.
      - Nano tier (< 1K followers) → followers/following ratio is meaningless
        (nanos legitimately follow more than they have); drop that signal.
        Instead of pretending these creators are bots, we score them on the
        signals we can actually evaluate.

    This is NOT a forensic analysis; it's a directional flag for Engine 3.
    """
    if followers <= 0:
        return 0.0

    # ── Compute each signal independently. None means "we have no data". ──

    # 1. Engagement vs expected band for tier.
    eng_signal: float | None
    if engagement_rate_basis == "comments_only":
        eng_signal = None  # likes universally hidden — see compute_engagement_rate_v2
    else:
        suspect_below, healthy_min = expected_engagement_band(followers)
        if engagement_rate >= healthy_min:
            eng_signal = 0.0
        elif engagement_rate <= suspect_below:
            eng_signal = 1.0
        else:
            span = max(healthy_min - suspect_below, 0.01)
            eng_signal = (healthy_min - engagement_rate) / span
        eng_signal = max(0.0, min(1.0, eng_signal))

    # 2. Followers / following ratio.
    # Skip for nanos — a 200-following / 100-follower nano isn't a bot, that's
    # just early-stage organic behaviour.
    ratio_signal: float | None
    if classify_tier(followers) == "nano":
        ratio_signal = None
    elif following <= 0:
        ratio_signal = 0.0
    else:
        ratio = followers / following
        if ratio > 5:
            ratio_signal = 0.0
        elif ratio < 1.2:
            ratio_signal = 1.0
        else:
            ratio_signal = max(0.0, min(1.0, (5 - ratio) / 3.8))

    # 3. Comment quality. None when we couldn't fetch any comments.
    comment_signal: float | None
    if not comments:
        comment_signal = None
    else:
        comment_signal = comment_quality_score(comments)

    # 4. Bio quality — softened. Empty bio is a weak signal at best.
    if not bio and followers > 50_000:
        bio_signal: float = 0.4   # was 0.7 — way too aggressive
    elif not bio:
        bio_signal = 0.2          # was 0.3
    else:
        bio_signal = 0.0

    # ── Blend with renormalisation over only the present signals. ──

    base_weights = {
        "eng":    (eng_signal,    0.4),
        "ratio":  (ratio_signal,  0.2),
        "comment":(comment_signal,0.3),
        "bio":    (bio_signal,    0.1),
    }
    present = [(v, w) for (v, w) in base_weights.values() if v is not None]
    if not present:
        return 0.0

    total_w = sum(w for _, w in present) or 1.0
    score = sum(v * (w / total_w) for v, w in present)
    return round(max(0.0, min(1.0, score)), 3)


# ─────────────────────────────────────────────
# AUDIENCE TOP COUNTRIES — language + hashtag + name signals
# ─────────────────────────────────────────────

_ARABIC_CHAR_RE = re.compile(r"[؀-ۿ]")
_LATIN_LETTER_RE = re.compile(r"[A-Za-zÀ-ÿ]")
_FRENCH_DIACRITIC_RE = re.compile(r"[àâäéèêëîïôöùûüÿç]", re.IGNORECASE)


def _arabic_ratio(text: str) -> float:
    """Arabic-script share of the *letter* content (ignores emojis, digits,
    whitespace, punctuation, hashtag #, mention @). Avoids the bug where a
    long English caption with one Arabic hashtag still scores low because
    emojis and spaces inflate the denominator."""
    if not text:
        return 0.0
    arab = len(_ARABIC_CHAR_RE.findall(text))
    latin = len(_LATIN_LETTER_RE.findall(text))
    total_letters = arab + latin
    if total_letters == 0:
        return 0.0
    return arab / total_letters


def _french_signal(text: str) -> float:
    """Returns 0..1 by combining diacritic count + stopword presence."""
    if not text:
        return 0.0
    diacritics = len(_FRENCH_DIACRITIC_RE.findall(text)) / max(len(text), 1)
    words = re.findall(r"[a-zA-Zàâäéèêëîïôöùûüÿç']+", text.lower())
    if not words:
        return min(1.0, diacritics * 20)
    sw_hits = sum(1 for w in words if w in FRENCH_STOPWORDS)
    return min(1.0, (sw_hits / len(words)) * 2 + diacritics * 10)


# NA neighbour spillover — diaspora + cross-border consumption is a real thing,
# so any NA creator's audience is never 100% one country. Per primary country,
# share-eligible neighbours that get a small spillover weight.
NA_NEIGHBOURS = {
    "TN": ("DZ", "LY", "MA"),
    "MA": ("DZ", "TN", "LY"),
    "DZ": ("TN", "MA", "LY"),
    "LY": ("TN", "EG", "DZ"),
    "EG": ("LY", "MA", "TN"),
}


def infer_audience_countries(
    bio: str,
    captions: list[str],
    hashtags: list[str],
    comments_text: list[str] | None = None,
    primary_country: str = "",
    comment_darija_ratio: float = 0.0,
) -> dict:
    """Soft probability over NA country codes for the audience.

    Combines:
      (a) the creator's own country prior — but capped so it never collapses
          to a binary {"TN": 1.0, "other": 0.0};
      (b) explicit country/brand/city tokens in bio/captions/hashtags/comments;
      (c) language-mix of captions (Arabic vs French diaspora signals);
      (d) **Engine 2 `comment_darija_ratio` (audience-side)** — a much more
          direct audience signal than caption-language inference. When the
          backend has Engine 2 outputs available, it passes this through;
          otherwise it stays 0 and we fall back to (a)–(c) only.
      (e) a baseline "other" share for international diaspora (always present).

    Returns dict like {"TN": 0.65, "MA": 0.10, "DZ": 0.10, "other": 0.15}.
    Returns {} only when nothing signals an NA audience at all.
    """
    weights: dict[str, float] = {"TN": 0.0, "MA": 0.0, "DZ": 0.0, "LY": 0.0, "EG": 0.0, "other": 0.0}

    # Prior: the creator's own country drives most of their audience.
    if primary_country and primary_country in weights:
        weights[primary_country] += 3.0
        # Spillover to NA neighbours — diaspora reality (TN creator pulls some MA/DZ etc.)
        for neighbour in NA_NEIGHBOURS.get(primary_country, ()):
            if neighbour in weights:
                weights[neighbour] += 0.4
        # Always add some international diaspora.
        weights["other"] += 0.5

    # Country tokens in bio + captions + hashtags.
    blob_parts = [bio or ""] + (captions or []) + [h for h in (hashtags or [])]
    big_blob = " ".join(b.lower() for b in blob_parts if b)
    for token, country in COUNTRY_NAME_HINTS.items():
        if token in big_blob and country in weights:
            weights[country] += 1.5
    for token, country in COUNTRY_BRAND_HINTS.items():
        if token in big_blob and country in weights:
            weights[country] += 1.0
    if comments_text:
        comments_blob = " ".join(c.lower() for c in comments_text if c)
        for token, country in COUNTRY_NAME_HINTS.items():
            if token in comments_blob and country in weights:
                weights[country] += 0.7
        for city_token, (country, _city) in NORTH_AFRICAN_CITIES.items():
            if city_token in comments_blob and country in weights:
                weights[country] += 0.4

    # Language mix of captions — adds Tunisia/Morocco lean.
    full_caption = " ".join(captions or [])
    arab_r = _arabic_ratio(full_caption)
    fr_s = _french_signal(full_caption)
    if arab_r > 0.2:
        if primary_country in weights and primary_country != "":
            weights[primary_country] += 0.5
            for neighbour in NA_NEIGHBOURS.get(primary_country, ())[:2]:
                weights[neighbour] += 0.2
        else:
            for c in ("TN", "MA", "DZ"):
                weights[c] += 0.4
    if fr_s > 0.1:
        # French presence → diaspora bump (FR audiences) plus NA cousins.
        weights["other"] += 0.4
        for c in ("TN", "MA", "DZ"):
            weights[c] += 0.2

    # Engine 2 audience-side signal: how much of the audience comments in
    # Darija. This is a per-comment language detection (MARBERT + rule), so
    # it's a far more reliable audience-NA signal than caption inference.
    # >30% Darija comments saturates the bonus; below that, linear ramp.
    if comment_darija_ratio and comment_darija_ratio > 0.05:
        ramp = min(1.0, comment_darija_ratio / 0.3)
        if primary_country in weights and primary_country != "":
            weights[primary_country] += 1.5 * ramp
            for neighbour in NA_NEIGHBOURS.get(primary_country, ())[:2]:
                weights[neighbour] += 0.5 * ramp
        else:
            # Unknown creator country — distribute the Darija bump across
            # the three Maghreb cores so engine 4 has something to match.
            for c in ("TN", "MA", "DZ"):
                weights[c] += 0.6 * ramp

    total = sum(weights.values())
    if total == 0:
        return {}

    raw = {k: v / total for k, v in weights.items()}

    # Soft cap: no single country should claim more than 75% — hard 100% is a
    # tell that the heuristic ran out of signal, not that an audience really
    # is monolithic.
    SOFT_CAP = 0.75
    capped_country = None
    if primary_country and raw.get(primary_country, 0) > SOFT_CAP:
        excess = raw[primary_country] - SOFT_CAP
        raw[primary_country] = SOFT_CAP
        capped_country = primary_country
        # Redistribute excess: 60% to NA neighbours, 40% to "other".
        neighbours = [n for n in NA_NEIGHBOURS.get(primary_country, ()) if n in raw]
        neighbour_share = 0.6 * excess
        if neighbours:
            per = neighbour_share / len(neighbours)
            for n in neighbours:
                raw[n] += per
        else:
            raw["other"] += neighbour_share
        raw["other"] += 0.4 * excess

    # Drop near-zero entries to keep output readable, but always keep "other".
    pruned = {k: v for k, v in raw.items() if v >= 0.02 or k == "other" or k == capped_country}
    s = sum(pruned.values()) or 1.0
    return {k: round(v / s, 3) for k, v in pruned.items()}


# ─────────────────────────────────────────────
# LANGUAGE DETECTION (per-post)
# ─────────────────────────────────────────────

def detect_language(text: str) -> str:
    """Return one of: "ar", "darija", "fr", "en", "mixed", or "" for empty.

    Uses a *letter-only* Arabic/Latin ratio so emojis, hashtags `#` and
    mentions `@` don't dilute the signal. A caption with even one Arabic
    hashtag among English text now correctly registers as "mixed" rather
    than collapsing to "en".
    """
    if not text or not text.strip():
        return ""

    arab_chars = len(_ARABIC_CHAR_RE.findall(text))
    latin_chars = len(_LATIN_LETTER_RE.findall(text))
    total_letters = arab_chars + latin_chars

    has_darija = bool(_DARIJA_MARKER_RE.search(text))
    fr_s = _french_signal(text)

    if total_letters == 0:
        # Caption is just emojis/punctuation — no language signal.
        return ""

    arab_r = arab_chars / total_letters

    # Both scripts present in meaningful amounts → mixed.
    if arab_chars >= 4 and latin_chars >= 4 and 0.15 < arab_r < 0.85:
        return "mixed"

    if arab_r >= 0.6:
        return "darija" if has_darija else "ar"
    if has_darija and arab_r >= 0.2:
        return "darija"
    if fr_s > 0.15:
        return "fr"
    if latin_chars >= 3:
        return "en"
    if arab_chars >= 3:
        return "darija" if has_darija else "ar"
    return ""


# ─────────────────────────────────────────────
# GROWTH-RATE PROXY — engagement velocity
# ─────────────────────────────────────────────

def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2


def infer_growth_rate_proxy(posts: list) -> float:
    """Honest proxy for follower_growth_rate when we don't have longitudinal data.

    Compares MEDIAN engagement of the 3 most-recent posts vs the 3 oldest posts
    in the sample. Returns a percentage capped at ±15% — the proxy is noisy and
    a megastar with one viral old post should not get labeled "-50% declining."

    Returns 0.0 when:
      - fewer than 6 dated posts (sample too small to be meaningful)
      - older or recent group is fully zero (no engagement signal)
      - the engagement variance is so high that any delta is noise

    NOT actual follower growth — measures engagement velocity. Engine 3 should
    weight this lower than direct engagement metrics.
    """
    if not posts or len(posts) < 6:
        return 0.0
    dated = [p for p in posts if getattr(p, "date", "")]
    if len(dated) < 6:
        return 0.0
    dated.sort(key=lambda p: p.date)
    older = dated[:3]
    recent = dated[-3:]

    def eng_values(group):
        return [
            (getattr(p, "likes", 0) or 0) + (getattr(p, "comments_count", 0) or 0)
            for p in group
        ]

    old_vals = eng_values(older)
    new_vals = eng_values(recent)
    old_med = _median(old_vals)
    new_med = _median(new_vals)
    if old_med <= 0:
        return 0.0

    # Noise check: if max/min within either group exceeds 4x, the trend is dominated
    # by one viral outlier — return 0 rather than a misleading number.
    def too_noisy(vals: list[float]) -> bool:
        nonzero = [v for v in vals if v > 0]
        if not nonzero:
            return True
        return (max(nonzero) / min(nonzero)) > 4.0

    if too_noisy(old_vals) or too_noisy(new_vals):
        return 0.0

    delta = (new_med / old_med) - 1.0
    return round(max(-0.15, min(0.15, delta)) * 100, 2)
