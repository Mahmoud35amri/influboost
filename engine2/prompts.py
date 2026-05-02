"""Frozen Atlas-Chat prompt templates. Bumping PROMPT_VERSION invalidates cache."""
from __future__ import annotations


PROMPT_VERSION: str = "v1.0"

SYSTEM: str = (
    "You are a sentiment classifier for Maghrebi social media posts "
    "(Tunisian, Moroccan, Algerian Arabic in Arabic script or Arabizi). "
    "Output ONLY a JSON object, no commentary."
)

# Each tuple: (input_text, expected_json_output)
FEW_SHOT: list[tuple[str, str]] = [
    (
        "rani far7an bzaf b had l'kayen ❤️",
        '{"label":"positive","confidence":0.92,"reason":"far7an=happy,heart"}',
    ),
    (
        "ma3jbtnich had l'product, khasra l3wam",
        '{"label":"negative","confidence":0.88,"reason":"ma3jbtnich=I do not like"}',
    ),
    (
        "3andi reunion ghedwa f l3a9ila",
        '{"label":"neutral","confidence":0.80,"reason":"factual,no affect"}',
    ),
]


def build_prompt(text: str) -> str:
    """Concatenate SYSTEM + FEW_SHOT + the target text into a single prompt string."""
    parts = [SYSTEM, ""]
    for inp, out in FEW_SHOT:
        parts.append(f'Text: "{inp}"')
        parts.append(f"JSON: {out}")
        parts.append("")
    parts.append(f'Text: "{text}"')
    parts.append("JSON:")
    return "\n".join(parts)
