"""Engine 4 — Brand → Influencer Matching.

Consumes:
  - BrandProfile from Engine 1 (engine 1/output/brand_*.json)
  - InfluencerProfile from Engine 1 (engine 1/output/<user>_<platform>.json)
  - InfluencerScore from Engine 3 (engine3/output/<user>_score.json)
  - Optional admin_state.json for hide-flags (per hub.md spec)

Produces:
  - Ranked list of MatchResult per brand → engine4/output/match_<brand>_top<N>.json

Pipeline:
  1. Hard filters (country, hidden, min-score) — stage A
  2. Weighted cosine on feature vectors — stage B
  3. Diversification rerank — stage C (placeholder; real heuristic in v2)
  4. Per-match explanation generator — uses rule-based template
"""

from .matcher import match_brand
from .ranker import compute_match_score, per_dimension_cosines
from .explainer import explain, format_rejection
from .filters import passes_hard_filters, load_admin_state
from .weights import (
    MatchWeightProfile,
    get_profile,
    get_profile_for_goal,
    list_profiles,
)

__all__ = [
    "match_brand",
    "compute_match_score",
    "per_dimension_cosines",
    "explain",
    "format_rejection",
    "passes_hard_filters",
    "load_admin_state",
    "MatchWeightProfile",
    "get_profile",
    "get_profile_for_goal",
    "list_profiles",
]
