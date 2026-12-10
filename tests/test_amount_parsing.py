"""Amounts in repair estimates, written in French or English notation."""

import pytest

from vericlaim.agents import parse_amount
from vericlaim.pipeline import process_claim


@pytest.mark.parametrize("text, expected", [
    ("1850 EUR", 1850),
    ("1 320,00 EUR", 1320),
    ("1 320,00 EUR", 1320),   # non-breaking space
    ("1 320,00 EUR", 1320),   # narrow non-breaking space (French typography)
    ("1.320,00 EUR", 1320),
    ("1,320.00 EUR", 1320),
    ("1 320 EUR", 1320),
    ("1850,5 EUR", 1850.5),
    ("1850.50 EUR", 1850.5),
    ("12 345,67 EUR", 12345.67),
    ("1850 EUR (2 pieces)", 1850),
    ("no amount", None),
])
def test_parse_amount(text, expected):
    assert parse_amount(text) == expected


def test_french_formatted_estimate_end_to_end(dataset, tmp_path):
    """CLM-SYN-001 with its estimate written as '1 850,00 EUR' gives the same decision."""
    estimate = tmp_path / "repair-estimate-fr.txt"
    original = (dataset.path / "../sample-claim/repair-estimate.txt").read_text(encoding="utf-8")
    estimate.write_text(original.replace("1850 EUR", "1 850,00 EUR"), encoding="utf-8")
    raw = {
        **dataset.claims["CLM-SYN-001"],
        "attachments": ["../sample-claim/damage-left-side.svg", str(estimate)],
    }

    decision, _ = process_claim(raw, dataset)

    assert decision.decision == "covered"
    assert decision.route == "automatic"
    assert decision.fraud_signals == []
    assert decision.eligible_amount_eur == 1550
