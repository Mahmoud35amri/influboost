"""Atlas-Chat prompt template for funnel-stage classification.

This sits parallel to engine2/prompts.py (sentiment) — separate prompt, separate
version. Bumping INTENT_PROMPT_VERSION invalidates the in-memory intent cache.

The model is asked to pick from 6 labels: TUFO/MUFO/BUFO/complaint/off_topic/none.
Few-shot examples cover Darija (Arabic + Arabizi), French, English, and code-switch.
"""
from __future__ import annotations


INTENT_PROMPT_VERSION: str = "v1"

VALID_INTENT_LABELS: set[str] = {
    "TUFO", "MUFO", "BUFO", "complaint", "off_topic", "none",
}


_SYSTEM: str = (
    "You are a marketing-funnel classifier for Maghrebi social media comments "
    "(Tunisian, Moroccan, Algerian Arabic in Arabic script or Arabizi, French, "
    "English, code-switched). For each comment, output ONE of these labels:\n"
    "  - BUFO: explicit buy intent (\"I'll buy this\", \"ana neshreha\", \"bch nechri\")\n"
    "  - MUFO: consideration / info-seeking (\"how much?\", \"where to buy?\", \"size?\")\n"
    "  - TUFO: generic affinity / awareness (\"love this\", \"behi\", \"sa77a\")\n"
    "  - complaint: negative feedback about the product/brand (\"khayba\", \"too expensive\")\n"
    "  - off_topic: tag-spam / follow-back / unrelated promo\n"
    "  - none: no clear funnel signal\n"
    "Output ONLY a JSON object: {\"label\": \"<one of above>\", \"confidence\": 0.0-1.0}. "
    "No commentary."
)


# Few-shot examples — diverse across dialects and labels
_FEW_SHOT: list[tuple[str, str]] = [
    # BUFO
    (
        "ana neshreha lyoum dispo ?",
        '{"label":"BUFO","confidence":0.93}',
    ),
    (
        "bch nechri wahda 3andi 3id miled ghedwa",
        '{"label":"BUFO","confidence":0.92}',
    ),
    (
        "j'achète ça demain promis 🛒",
        '{"label":"BUFO","confidence":0.90}',
    ),
    # MUFO
    (
        "kadech tsewi ? lien svp",
        '{"label":"MUFO","confidence":0.91}',
    ),
    (
        "where can I find this in Tunis?",
        '{"label":"MUFO","confidence":0.88}',
    ),
    (
        "is it still available, what size do you have",
        '{"label":"MUFO","confidence":0.86}',
    ),
    # TUFO
    (
        "behi 😍 sa77a 3lik",
        '{"label":"TUFO","confidence":0.85}',
    ),
    (
        "magnifique ma belle",
        '{"label":"TUFO","confidence":0.82}',
    ),
    # complaint
    (
        "khayba w ghalia barcha ma tswech",
        '{"label":"complaint","confidence":0.90}',
    ),
    (
        "déçu de la qualité, ça ne vaut pas le prix",
        '{"label":"complaint","confidence":0.88}',
    ),
    # off_topic
    (
        "@user1 @user2 @user3",
        '{"label":"off_topic","confidence":0.95}',
    ),
    (
        "follow back plz, check my page 🔥",
        '{"label":"off_topic","confidence":0.94}',
    ),
    # none
    (
        "❤️",
        '{"label":"none","confidence":0.65}',
    ),
    (
        "first",
        '{"label":"none","confidence":0.80}',
    ),
]


def build_intent_prompt(text: str) -> str:
    """Concat SYSTEM + FEW_SHOT + target text in chat-style format."""
    parts = [f"System: {_SYSTEM}", ""]
    for inp, out in _FEW_SHOT:
        parts.append(f"User: {inp}")
        parts.append(f"Assistant: {out}")
        parts.append("")
    parts.append(f"User: {text}")
    parts.append("Assistant:")
    return "\n".join(parts)
