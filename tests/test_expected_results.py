"""Every synthetic case must match data/synthetic-dataset/expected-results.json."""

import json

import pytest

from vericlaim.data import DATASET_DIR
from vericlaim.pipeline import run_claim

EXPECTED = json.loads((DATASET_DIR / "expected-results.json").read_text(encoding="utf-8"))


def test_every_claim_has_an_expected_result(dataset):
    assert {e["claim_id"] for e in EXPECTED} == set(dataset.claims)


@pytest.mark.parametrize("expected", EXPECTED, ids=[e["claim_id"] for e in EXPECTED])
def test_case_matches_expected(dataset, expected):
    decision, store = run_claim(expected["claim_id"], dataset)

    assert decision.decision == expected["coverage_decision"]
    assert decision.route == expected["route"]
    assert decision.fraud_risk == expected["fraud_risk"]
    assert set(expected["required_citations"]) <= set(decision.citations)
    assert all(store.find(c) is not None for c in decision.citations)
    assert decision.errors == []
