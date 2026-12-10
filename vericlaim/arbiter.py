"""Blind arbiter: decides from the EvidenceStore only.

It receives no file paths and no raw attachments, so it cannot read them.
The rules are written for the synthetic contract (clauses C-01 to C-05).
An LLM could later write the explanation, but the citation check stays in code.
"""

import datetime as dt
import re

from .fraud import REVIEW_THRESHOLD, risk_level
from .models import Decision, EvidenceStore

# Policy coverage needed for each incident type.
COVERAGE_FOR_INCIDENT = {"collision": "collision_damage", "theft": "theft", "glass": "glass"}
# Incident types the contract excludes, with the clause that says so.
EXCLUSIONS = {"mechanical_failure": "C-02"}
# Below this confidence, a human confirms the decision.
MIN_CONFIDENCE = 0.7


def decide(store: EvidenceStore) -> Decision:
    def attr(evidence_id: str, key: str):
        return store.find(evidence_id).attributes[key]

    incident_type = attr("ev-form-incident-type", "incident_type")
    incident_date = dt.date.fromisoformat(attr("ev-form-incident-date", "incident_date"))
    coverage = attr("ev-policy-coverage", "coverage")
    start = dt.date.fromisoformat(attr("ev-policy-period", "effective_from"))
    end = dt.date.fromisoformat(attr("ev-policy-period", "effective_to"))
    needed = COVERAGE_FOR_INCIDENT.get(incident_type)
    fraud = store.fraud
    signal_ids = _evidence_ids_in(fraud.signals)

    # 1. The contract excludes this kind of event: nothing to pay.
    if incident_type in EXCLUSIONS:
        clause = EXCLUSIONS[incident_type]
        return _make(store, "not_covered", "automatic", ["ev-form-incident-type", clause],
                     f"'{incident_type}' is excluded by {clause}.")

    # 2. No rule for this incident type: a human decides.
    if needed is None:
        return _make(store, "undetermined", "human_review", ["ev-form-incident-type"],
                     f"No coverage rule for incident type '{incident_type}'.")

    # 3. Coverage missing from the policy, or incident outside the policy period.
    if needed not in coverage:
        return _make(store, "not_covered", "automatic", ["ev-form-incident-type", "ev-policy-coverage"],
                     f"The policy does not include '{needed}' coverage.")
    if not start <= incident_date <= end:
        return _make(store, "not_covered", "automatic",
                     ["ev-form-incident-date", "ev-policy-period", "C-01"],
                     f"The incident on {incident_date} is outside the policy period "
                     f"({start} to {end}), see C-01.")

    # 4. Contradictions: fraud review. A signal is not proof of fraud (C-04).
    if fraud.score >= REVIEW_THRESHOLD:
        return _make(store, "undetermined", "fraud_review", ["C-01", "C-04", *signal_ids],
                     f"{len(fraud.signals)} contradiction(s) need a fraud review (C-04). "
                     "This is not an accusation of fraud.")

    # 5. Missing evidence (C-03) or other issues: a human reviews.
    issues = store.consistency.issues
    if store.consistency.status != "consistent":
        missing = [i for i in issues if i.startswith("missing_evidence")]
        # Missing-evidence issues name ids that do not exist, so cite only the others.
        others = [i for i in issues if not i.startswith("missing_evidence")]
        citations = (["C-03"] if missing else []) + (["C-04"] if fraud.signals else [])
        return _make(store, "undetermined", "human_review",
                     citations + _evidence_ids_in(others),
                     "Evidence is incomplete or ambiguous: " + "; ".join(issues),
                     fraud_risk="unknown" if missing else None)

    # 6. Covered: pay the estimate minus the deductible (C-05).
    estimate = attr("ev-pdf-estimate-amount", "amount_eur")
    deductible = attr("ev-policy-deductible", "deductible_eur")
    eligible = max(0.0, estimate - deductible)
    damage_images = [
        e.evidence_id for e in store.evidences
        if e.source_type == "image" and e.attributes.get("damage_visible")
    ]
    citations = [
        "ev-form-incident-type", "ev-form-incident-date", "ev-policy-coverage",
        "ev-policy-period", *damage_images, "ev-pdf-estimate-amount",
        "ev-policy-deductible", "C-01", "C-05",
    ]
    decision = _make(store, "covered", "automatic", citations,
                     f"'{incident_type}' is covered under '{needed}' (C-01). Eligible amount: "
                     f"{estimate:g} EUR estimate minus {deductible:g} EUR deductible = "
                     f"{eligible:g} EUR (C-05).",
                     eligible_amount_eur=eligible)
    if decision.confidence < MIN_CONFIDENCE:
        decision = decision.model_copy(update={
            "route": "human_review",
            "explanation": decision.explanation + " Confidence is low: a human confirms.",
        })
    return decision


def _make(store: EvidenceStore, decision: str, route: str, citations: list[str],
          explanation: str, fraud_risk: str | None = None,
          eligible_amount_eur: float | None = None) -> Decision:
    """Build a Decision. Its confidence is the weakest cited evidence."""
    cited = [store.find(c) for c in citations]
    return Decision(
        claim_id=store.claim_id,
        decision=decision,
        route=route,
        fraud_score=store.fraud.score,
        fraud_risk=fraud_risk or risk_level(store.fraud.score),
        fraud_signals=store.fraud.signals,
        eligible_amount_eur=eligible_amount_eur,
        citations=citations,
        confidence=min((e.confidence for e in cited if e), default=0.0),
        explanation=explanation,
    )


def _evidence_ids_in(texts: list[str]) -> list[str]:
    return list(dict.fromkeys(i for t in texts for i in re.findall(r"ev-[a-z0-9-]+", t)))
