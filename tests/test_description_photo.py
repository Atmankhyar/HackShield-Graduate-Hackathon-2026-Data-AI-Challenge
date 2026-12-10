"""The declared description must match where the photos show damage."""

import pytest

from vericlaim.pipeline import process_claim
from vericlaim.zones import description_areas


@pytest.mark.parametrize("text, expected", [
    ("Lateral impact while parking.", ["left", "right"]),
    ("Front impact at low speed.", ["front"]),
    ("Rear-end collision: another car hit the back.", ["rear"]),
    ("Front left door dented by a van.", ["front", "left", "right"]),
    ("Choc lateral gauche lors d'une manoeuvre.", ["left", "right"]),
    ("Major damage reported after an overnight incident.", []),
    ("The car backed into a pole.", []),  # "backed" is not "back"
])
def test_description_areas(text, expected):
    assert description_areas(text) == expected


def _with_description(dataset, description):
    raw = dataset.claims["CLM-SYN-001"]
    return {**raw, "incident": {**raw["incident"], "description": description}}


def test_rear_impact_with_left_door_photo_is_flagged(dataset):
    """CLM-SYN-001's photo shows the left door; a rear-end story contradicts it."""
    decision, _ = process_claim(_with_description(dataset, "Rear-end collision at a red light."), dataset)

    assert any(s.startswith("description_photo_mismatch") for s in decision.fraud_signals)
    assert decision.decision == "undetermined"
    assert decision.route != "automatic"
    assert "ev-form-incident-description" in decision.citations


@pytest.mark.parametrize("description", [
    "Lateral impact while parking.",          # side matches the left door
    "Front left door hit by a trolley.",      # names the same area
    "Damage found the next morning.",         # names no area: nothing to compare
])
def test_matching_or_vague_description_is_not_flagged(dataset, description):
    decision, _ = process_claim(_with_description(dataset, description), dataset)

    assert decision.fraud_signals == []
    assert decision.route == "automatic"
