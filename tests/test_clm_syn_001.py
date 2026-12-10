"""Detailed tests on CLM-SYN-001: amounts, traceability and broken inputs.

The expected decision of every case is checked in test_expected_results.py.
"""

import pytest

from vericlaim.arbiter import decide
from vericlaim.citations import enforce_citations
from vericlaim.models import EvidenceStore
from vericlaim.pipeline import process_claim, run_claim

CLAIM_ID = "CLM-SYN-001"


@pytest.fixture(scope="module")
def result(dataset):
    return run_claim(CLAIM_ID, dataset)


def test_deductible_is_applied(result):
    decision, _ = result
    assert decision.eligible_amount_eur == 1550  # 1850 EUR estimate - 300 EUR deductible


def test_every_citation_exists_in_the_store(result):
    decision, store = result
    assert decision.citations
    assert all(store.find(c) is not None for c in decision.citations)
    assert decision.errors == []


def test_arbiter_only_needs_the_evidence_store(result):
    """Blind arbiter: a store rebuilt from its JSON alone gives the same decision."""
    decision, store = result
    reloaded = EvidenceStore.model_validate_json(store.model_dump_json())
    ignore = {"errors", "latency_ms"}
    assert decide(reloaded).model_dump(exclude=ignore) == decision.model_dump(exclude=ignore)


def test_invented_citation_is_rejected(result):
    decision, store = result
    forged = decision.model_copy(update={"citations": [*decision.citations, "ev-made-up"]})

    checked = enforce_citations(forged, store)

    assert checked.decision == "undetermined"
    assert checked.route == "human_review"
    assert [e.state for e in checked.errors] == ["citation_invalid"]
    assert "ev-made-up" in checked.errors[0].message


def test_missing_estimate_goes_to_human_review(dataset):
    """Perturbation: the repair estimate file is gone."""
    raw = {
        **dataset.claims[CLAIM_ID],
        "attachments": ["../sample-claim/damage-left-side.svg", "../sample-claim/missing-estimate.txt"],
    }

    decision, _ = process_claim(raw, dataset)

    assert decision.decision == "undetermined"
    assert decision.route == "human_review"
    assert "C-03" in decision.citations
    assert any(e.state == "invalid_input" for e in decision.errors)


def test_invalid_date_is_rejected(dataset):
    """Perturbation: the incident date is not a date."""
    raw = dataset.claims[CLAIM_ID]
    broken = {**raw, "incident": {**raw["incident"], "date": "17/11/2026"}}

    decision, store = process_claim(broken, dataset)

    assert store is None
    assert decision.route == "human_review"
    assert [e.state for e in decision.errors] == ["invalid_input"]
