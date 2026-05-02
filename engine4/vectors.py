"""Engine 4 — Feature vector builders + cosine.

Both brands and influencers map to the same labeled vector slices so we can
cosine-compare them dimension by dimension. Per-dimension cosines also feed
the derived scores (cultural_fit, niche_fit) returned to the UI.
"""
import sys, os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import BrandProfile, InfluencerProfile


# ─────────────────────────────────────────────────────────────────────
# Shared label spaces — keep these in sync between brand + influencer.
# ─────────────────────────────────────────────────────────────────────

INDUSTRIES = [
    "fashion", "beauty", "food", "tech", "telecom", "ecommerce",
    "health", "education", "real_estate", "automotive", "travel",
    "music", "sports", "comedy", "art",
]

# Per-industry sibling weights for the soft industry vector. Applied
# symmetrically to brand AND creator so cosine math behaves:
#   - exact match (fashion × fashion)   → 1.0
#   - sibling     (fashion × beauty)    → ~0.86
#   - cousin      (ecommerce × fashion) → ~0.21 (consumer-goods adjacent)
#   - unrelated   (telecom × music)     → 0.0
# Replaces the binary one-hot for industry only — every other dim still
# uses one-hot / distribution vectors as before.
RELATED_INDUSTRIES: dict[str, dict[str, float]] = {
    "fashion":     {"beauty": 0.6, "art": 0.3},
    "beauty":      {"fashion": 0.6, "health": 0.4},
    "tech":        {"telecom": 0.6, "ecommerce": 0.5, "education": 0.3},
    "telecom":     {"tech": 0.6, "ecommerce": 0.4},
    "ecommerce":   {"tech": 0.5, "fashion": 0.3, "telecom": 0.4, "beauty": 0.3},
    "food":        {"health": 0.4, "travel": 0.2},
    "health":      {"food": 0.4, "sports": 0.4, "beauty": 0.4},
    "sports":      {"health": 0.4, "automotive": 0.2},
    "music":       {"comedy": 0.4, "art": 0.4},
    "comedy":      {"music": 0.4, "art": 0.3},
    "art":         {"music": 0.4, "fashion": 0.3, "comedy": 0.3},
    "travel":      {"automotive": 0.3, "food": 0.2},
    "automotive":  {"travel": 0.3, "sports": 0.2},
    "education":   {"tech": 0.3},
    "real_estate": {"travel": 0.2, "automotive": 0.2},
}


def _industry_soft_vector(industry: str) -> list[float]:
    """Soft industry vector — primary slot 1.0, sibling slots from RELATED_INDUSTRIES.

    Applied to both brand and creator (symmetric) so cosine math still gives
    a clean 1.0 for exact matches. Unknown / empty industries collapse to a
    zero vector → cosine = 0 against anything (preserves the missing-at-random
    semantics).
    """
    key = (industry or "").lower().strip()
    vec = [0.0] * len(INDUSTRIES)
    if key not in INDUSTRIES:
        return vec
    vec[INDUSTRIES.index(key)] = 1.0
    for sibling, w in RELATED_INDUSTRIES.get(key, {}).items():
        if sibling in INDUSTRIES:
            vec[INDUSTRIES.index(sibling)] = w
    return vec

NA_COUNTRIES = ["TN", "MA", "DZ", "LY", "EG", "other"]

AGE_BUCKETS = ["13-17", "18-24", "25-34", "35-44", "45-54", "55+"]
_AGE_BUCKET_RANGES = [(13, 17), (18, 24), (25, 34), (35, 44), (45, 54), (55, 80)]

GENDERS = ["male", "female"]


def _onehot(value: str, options: list[str]) -> list[float]:
    vec = [0.0] * len(options)
    if value in options:
        vec[options.index(value)] = 1.0
    return vec


def _dist_to_vector(d: dict, options: list[str]) -> list[float]:
    return [float(d.get(opt, 0.0)) for opt in options]


# ─────────────────────────────────────────────────────────────────────
# Influencer vector — straightforward read from the dataclass.
# ─────────────────────────────────────────────────────────────────────

def build_influencer_vector(profile: InfluencerProfile) -> dict[str, list[float]]:
    return {
        "industry":         _industry_soft_vector(profile.niche or ""),
        "country":          _onehot(profile.country or "", NA_COUNTRIES),
        "audience_age":     _dist_to_vector(profile.audience_age_split, AGE_BUCKETS),
        "audience_gender":  _dist_to_vector(profile.audience_gender_split, GENDERS),
        "audience_country": _dist_to_vector(profile.audience_top_countries, NA_COUNTRIES),
    }


# ─────────────────────────────────────────────────────────────────────
# Brand vector — brand fields are looser, so we parse range-style targets.
# ─────────────────────────────────────────────────────────────────────

def _parse_brand_age_target(target: str) -> dict:
    """Convert '18-34' → smooth distribution across AGE_BUCKETS."""
    if not target or "-" not in target:
        return {b: 1.0 / len(AGE_BUCKETS) for b in AGE_BUCKETS}
    try:
        lo, hi = (int(x) for x in target.split("-", 1))
    except ValueError:
        return {b: 1.0 / len(AGE_BUCKETS) for b in AGE_BUCKETS}

    raw: dict[str, float] = {}
    for label, (b_lo, b_hi) in zip(AGE_BUCKETS, _AGE_BUCKET_RANGES):
        ovl = max(0, min(hi, b_hi) - max(lo, b_lo) + 1)
        bucket_size = b_hi - b_lo + 1
        raw[label] = ovl / bucket_size

    total = sum(raw.values()) or 1.0
    return {label: w / total for label, w in raw.items()}


def _parse_brand_gender_target(target: str) -> dict:
    t = (target or "").lower()
    if t == "male":
        return {"male": 0.85, "female": 0.15}
    if t == "female":
        return {"female": 0.85, "male": 0.15}
    return {"male": 0.5, "female": 0.5}


def _audience_country_from_brand(brand: BrandProfile) -> dict:
    """For audience_country we treat the brand's target_country as a soft
    distribution: 0.7 to target, 0.3 spread to NA neighbours + other.
    Avoids a binary one-hot that produces brittle cosines."""
    if not brand.target_country or brand.target_country not in NA_COUNTRIES:
        # No country target → uniform NA-ish, with `other` as the dominant pick.
        return {c: 1.0 / len(NA_COUNTRIES) for c in NA_COUNTRIES}

    tc = brand.target_country
    dist = {c: 0.0 for c in NA_COUNTRIES}
    dist[tc] = 0.7
    neighbours = [c for c in NA_COUNTRIES if c not in (tc, "other")]
    if neighbours:
        share = 0.2 / len(neighbours)
        for n in neighbours:
            dist[n] = share
    dist["other"] = 0.1
    return dist


def build_brand_vector(brand: BrandProfile) -> dict[str, list[float]]:
    return {
        "industry":         _industry_soft_vector(brand.industry or ""),
        "country":          _onehot(brand.target_country or "", NA_COUNTRIES),
        "audience_age":     _dist_to_vector(_parse_brand_age_target(brand.target_audience_age), AGE_BUCKETS),
        "audience_gender":  _dist_to_vector(_parse_brand_gender_target(brand.target_audience_gender), GENDERS),
        "audience_country": _dist_to_vector(_audience_country_from_brand(brand), NA_COUNTRIES),
    }


# ─────────────────────────────────────────────────────────────────────
# Cosine helper.
# ─────────────────────────────────────────────────────────────────────

def cosine(v1: list[float], v2: list[float]) -> float:
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = sum(a * a for a in v1) ** 0.5
    n2 = sum(b * b for b in v2) ** 0.5
    if n1 == 0 or n2 == 0:
        return 0.0
    return dot / (n1 * n2)
