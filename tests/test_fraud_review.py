"""Clause C-04: each material contradiction alone requires a fraud review."""

import pytest

from vericlaim.fraud import REVIEW_THRESHOLD, WEIGHTS
from vericlaim.pipeline import process_claim

SAMPLE = "../sample-claim"


def test_every_signal_alone_reaches_the_threshold():
    assert min(WEIGHTS.values()) >= REVIEW_THRESHOLD


# Each perturbation of CLM-SYN-001 creates exactly one contradiction.

def declared_amount_differs(raw, dataset, tmp_path):
    return {**raw, "estimated_amount_eur": 3000}  # the estimate says 1850 EUR


def incident_after_estimate(raw, dataset, tmp_path):
    return {**raw, "incident": {**raw["incident"], "date": "2026-11-20"}}  # estimate dated 2026-11-18


def rear_end_description(raw, dataset, tmp_path):
    return {**raw, "incident": {**raw["incident"], "description": "Rear-end collision at a red light."}}


def estimate_for_another_zone(raw, dataset, tmp_path):
    original = (dataset.path / SAMPLE / "repair-estimate.txt").read_text(encoding="utf-8")
    estimate = tmp_path / "estimate-front.txt"
    estimate.write_text(
        original.replace("aile avant gauche et portiere avant gauche", "pare-chocs avant"),
        encoding="utf-8",
    )
    return {**raw, "attachments": [f"{SAMPLE}/damage-left-side.svg", str(estimate)]}


@pytest.mark.parametrize("perturb, signal", [
    (declared_amount_differs, "amount_mismatch"),
    (incident_after_estimate, "estimate_before_incident"),
    (rear_end_description, "description_photo_mismatch"),
    (estimate_for_another_zone, "damage_zone_mismatch"),
], ids=["amount", "date", "description", "zone"])
def test_single_contradiction_goes_to_fraud_review(dataset, tmp_path, perturb, signal):
    raw = perturb(dataset.claims["CLM-SYN-001"], dataset, tmp_path)

    decision, _ = process_claim(raw, dataset)

    assert [s.split(":")[0] for s in decision.fraud_signals] == [signal]
    assert decision.decision == "undetermined"
    assert decision.route == "fraud_review"
    assert decision.fraud_risk == "high"
    assert "C-04" in decision.citations
