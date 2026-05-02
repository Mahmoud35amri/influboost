"""Engine 3 — Influencer Scoring.

Consumes:
  - InfluencerProfile from Engine 1 (engine 1/output/*.json)
  - InfluencerSentiment + AuthenticityReport from Engine 2 (optional — graceful degrade)

Produces:
  - InfluencerScore + verdicts dict + weakest-component flag → engine3/output/<username>_score.json
"""

from .scorer import score_one
from .weights import get_profile, list_profiles, redistribute_when_no_sentiment
from .verdicts import to_verdict, weakest_component

__all__ = [
    "score_one",
    "get_profile",
    "list_profiles",
    "redistribute_when_no_sentiment",
    "to_verdict",
    "weakest_component",
]
