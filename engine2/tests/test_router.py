"""Tests for engine2.router — no real ML models loaded.

All model singletons are replaced via monkeypatch before any import of
router internals triggers model loading.  Fixtures come from conftest.py.
"""
from __future__ import annotations

import os
import sys

import pytest

# Ensure the repo root is importable so that `from models import ...` works
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from engine2.lang_detect import Language
from engine2.router import route, route_batch
from engine2.thresholds import DEFAULT_THRESHOLDS

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _patch_clients(monkeypatch, tier1_client, tier2_client):
    """Replace _marbert() and _atlas() singletons with mock clients."""
    monkeypatch.setattr("engine2.router._marbert", lambda: tier1_client)
    monkeypatch.setattr("engine2.router._atlas", lambda: tier2_client)


# ---------------------------------------------------------------------------
# 1. Tier-1 accepted on high confidence
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_tier1_accepted_high_confidence(monkeypatch, mock_client, low_confidence_client):
    """When tier-1 returns confidence >= threshold, the result is returned
    immediately without calling Atlas (tier-2)."""
    # mock_client returns 0.91 for positive hints — well above 0.78 Arabic threshold
    _patch_clients(monkeypatch, mock_client, low_confidence_client)

    # Arabic text with a positive hint so mock_client yields conf=0.91
    text = "هاد الجلابة عجباتني بزاف بنين"  # detected as DARIJA_AR (threshold 0.78)
    result = route(text, text_id="t1")

    assert result is not None
    assert result.text_id == "t1"
    # Must come from tier-1 (mock_client model_id), NOT from low_confidence_client
    assert result.confidence == 0.91


# ---------------------------------------------------------------------------
# 2. Tier-2 escalation on low confidence
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_tier2_escalation_low_confidence(monkeypatch, mock_client, low_confidence_client):
    """When tier-1 returns confidence < threshold (0.40), route() escalates
    and returns the Atlas (tier-2) result."""
    # low_confidence_client as tier-1 → always yields 0.40
    # mock_client as tier-2 Atlas — will return 0.91 for positive hint
    _patch_clients(monkeypatch, low_confidence_client, mock_client)

    # Arabic text — threshold 0.78; 0.40 < 0.78 → must escalate
    text = "راني فرحان بزاف"
    result = route(text, text_id="t2")

    assert result is not None
    assert result.text_id == "t2"
    # Result must come from tier-2 (mock_client), so confidence reflects its value
    # mock_client uses keyword hints: "far7an" not present but neutral → 0.65 default
    # Any confidence != 0.40 confirms tier-2 was used
    assert result.confidence != 0.40


# ---------------------------------------------------------------------------
# 3. Arabic text routes to MARBERT (tier-1)
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_arabic_routes_to_marbert(monkeypatch, mock_client, low_confidence_client):
    """Arabic text must use the _marbert() singleton as tier-1.

    We verify by giving tier-1 a mock that returns 0.91 (above threshold) and
    tier-2 one that returns 0.40 — if tier-1 is used the result is 0.91."""
    _patch_clients(monkeypatch, mock_client, low_confidence_client)

    # Pure MSA Arabic — no dialect markers → Language.ARABIC (threshold 0.78)
    text = "صباح الخير من القاهرة مرحبا بكم"
    # mock_client → neutral at 0.65 (no hints) — still >= 0.78? No.
    # Use a text with a positive hint to push conf to 0.91.
    text_with_hint = "صباح الخير بنين"  # "بنين" is a positive hint → 0.91
    result = route(text_with_hint, text_id="t3")

    assert result.text_id == "t3"
    # tier-1 (mock_client) accepted → conf 0.91, NOT low_confidence_client's 0.40
    assert result.confidence == 0.91


# ---------------------------------------------------------------------------
# 4. French always escalates (threshold 0.99)
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_french_always_escalates(monkeypatch, mock_client, low_confidence_client):
    """French has threshold 0.99.  Even when tier-1 returns 0.91 the router
    must escalate to tier-2 because 0.91 < 0.99."""
    # tier-1 returns up to 0.91 (mock_client); tier-2 is low_confidence_client (0.40)
    _patch_clients(monkeypatch, mock_client, low_confidence_client)

    # French sentence — no Arabizi, no Arabic script, has French marker
    text = "Je suis très content de cette nouvelle collection merci"
    result = route(text, text_id="t4")

    assert result.text_id == "t4"
    # Tier-2 (low_confidence_client) was used → confidence is 0.40
    assert result.confidence == pytest.approx(0.40)


# ---------------------------------------------------------------------------
# 5. Arabizi always escalates (threshold 0.99)
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_arabizi_always_escalates(monkeypatch, mock_client, low_confidence_client):
    """Arabizi threshold is 0.99, so any realistic confidence triggers escalation."""
    # tier-1 returns 0.91 (mock_client); tier-2 is low_confidence_client (0.40)
    _patch_clients(monkeypatch, mock_client, low_confidence_client)

    # Classic Arabizi with digit substitution
    text = "rani far7an bzaf 3lik wallah"
    result = route(text, text_id="t5")

    assert result.text_id == "t5"
    # Tier-2 used → confidence 0.40
    assert result.confidence == pytest.approx(0.40)


# ---------------------------------------------------------------------------
# 6. route_batch preserves order
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_route_batch_preserves_order(monkeypatch, mock_client, low_confidence_client):
    """route_batch must return results in the same positional order as input."""
    _patch_clients(monkeypatch, mock_client, low_confidence_client)

    items = [
        ("صباح الخير من القاهرة بنين", "id-0"),
        ("Je suis très content merci", "id-1"),
        ("راني فرحان بزاف", "id-2"),
        ("I love this product so much thank you", "id-3"),
    ]

    results = route_batch(items)

    assert len(results) == len(items)
    for i, (_, expected_id) in enumerate(items):
        assert results[i].text_id == expected_id, (
            f"Position {i}: expected text_id={expected_id!r}, got {results[i].text_id!r}"
        )


# ---------------------------------------------------------------------------
# 7. route_batch mixed confidence — some accepted, some escalated
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_route_batch_mixed_confidence(monkeypatch, mock_client, low_confidence_client):
    """Items with tier-1 confidence >= threshold keep tier-1 result;
    low-confidence items get tier-2 result.  All positions must be correct."""
    # tier-1: mock_client returns 0.91 on positive hints, 0.65 on neutral
    # tier-2: low_confidence_client returns 0.40 always
    _patch_clients(monkeypatch, mock_client, low_confidence_client)

    # Arabic (threshold 0.78):
    #   "بنين" hint → tier-1 conf=0.91 >= 0.78 → stays tier-1
    #   neutral Arabic → tier-1 conf=0.65 < 0.78 → escalates to tier-2 (0.40)
    items = [
        ("هذا كلام عادي", "neutral-arabic"),   # neutral → 0.65 < 0.78 → escalate
        ("صباح الخير بنين", "positive-arabic"),  # positive hint → 0.91 >= 0.78 → accept
    ]

    results = route_batch(items)

    assert len(results) == 2

    # Position 0: neutral Arabic escalated → tier-2 (0.40)
    assert results[0].text_id == "neutral-arabic"
    assert results[0].confidence == pytest.approx(0.40), (
        f"Expected escalated conf=0.40, got {results[0].confidence}"
    )

    # Position 1: positive Arabic accepted by tier-1 → 0.91
    assert results[1].text_id == "positive-arabic"
    assert results[1].confidence == pytest.approx(0.91), (
        f"Expected tier-1 conf=0.91, got {results[1].confidence}"
    )


# ---------------------------------------------------------------------------
# 8. Custom thresholds override defaults
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_custom_thresholds_override(monkeypatch, mock_client, low_confidence_client):
    """Passing custom thresholds to route() overrides DEFAULT_THRESHOLDS.

    We set Arabic threshold to 0.99 (forcing escalation) even though the default
    is 0.78 and tier-1 would normally be accepted at 0.91."""
    # tier-1: mock_client → 0.91 on positive hint
    # tier-2: low_confidence_client → 0.40
    _patch_clients(monkeypatch, mock_client, low_confidence_client)

    custom_thresholds = {**DEFAULT_THRESHOLDS, Language.DARIJA_AR: 0.99}

    # Positive Darija Arabic hint → tier-1 would return 0.91
    # With custom threshold 0.99, 0.91 < 0.99 → must escalate
    text = "هاد الجلابة عجباتني بزاف بنين"
    result = route(text, text_id="t8", thresholds=custom_thresholds)

    assert result.text_id == "t8"
    # tier-2 used → 0.40
    assert result.confidence == pytest.approx(0.40)
