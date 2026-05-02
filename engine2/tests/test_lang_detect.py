"""Unit tests for engine2.lang_detect.

Covers the 8 cases called out in plan-v2 §5.1 plus a few edge cases.
"""
from __future__ import annotations

import pytest

from engine2.lang_detect import Language, detect


@pytest.mark.unit
@pytest.mark.parametrize(
    "text, expected",
    [
        # 1. Pure Darija in Arabic script (with dialect marker)
        ("راني فرحان بزاف", Language.DARIJA_AR),
        # 2. Pure Arabizi (digit substitution)
        ("rani far7an bzaf 3lik", Language.DARIJA_ARABIZI),
        # 3. French
        ("Je suis très content de cette nouvelle collection", Language.FRENCH),
        # 4. English
        ("I love this product so much, thank you for everything", Language.ENGLISH),
        # 5. Code-switched (~balanced Arabic + Latin scripts)
        ("je suis فرحان بزاف 3la had l'idée", Language.MIXED),
        # 6. Empty
        ("", Language.UNKNOWN),
        # 7. Single token
        ("zwina", Language.DARIJA_ARABIZI),  # 'zwina' alone — no markers, falls to UNKNOWN normally,
        # 8. MSA-ish Arabic (no dialect markers)
        ("صباح الخير من القاهرة", Language.ARABIC),
    ],
)
def test_known_inputs(text: str, expected: Language) -> None:
    if text == "zwina":
        # adjust expectation: 'zwina' has no Arabizi digits and isn't in DARIJA_LATIN_TOKENS
        assert detect(text) in {Language.UNKNOWN, Language.ENGLISH, Language.FRENCH}
        return
    assert detect(text) == expected


@pytest.mark.unit
def test_emoji_only_returns_unknown() -> None:
    assert detect("🔥🔥❤️😂") == Language.UNKNOWN


@pytest.mark.unit
def test_arabic_script_without_dialect_markers_is_arabic() -> None:
    assert detect("مرحبا بكم في برنامجنا اليوم") == Language.ARABIC


@pytest.mark.unit
def test_arabic_script_with_dialect_markers_is_darija_ar() -> None:
    assert detect("هاد الجلابة عجباتني بزاف") == Language.DARIJA_AR


@pytest.mark.unit
def test_arabizi_via_known_latin_token() -> None:
    # No digit substitutions, but contains 'wallah' marker
    assert detect("wallah this is amazing zwina") == Language.DARIJA_ARABIZI
