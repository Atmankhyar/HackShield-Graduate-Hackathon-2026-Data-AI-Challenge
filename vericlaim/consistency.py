"""Consistency auditor: is the evidence complete and free of contradictions?"""

from .models import Consistency, Evidence, FraudAssessment

# Evidence needed before a claim can be decided automatically (clause C-03).
REQUIRED_EVIDENCE = {
    "ev-form-incident-description": "incident description",
    "ev-pdf-estimate-amount": "repair estimate amount",
}


def audit(evidences: list[Evidence], fraud: FraudAssessment) -> Consistency:
    ids = {e.evidence_id for e in evidences}
    issues = [
        f"missing_evidence: {label} [{evidence_id}]"
        for evidence_id, label in REQUIRED_EVIDENCE.items()
        if evidence_id not in ids
    ]
    if not any(e.source_type == "image" and e.attributes.get("damage_visible") for e in evidences):
        issues.append("missing_evidence: no image shows the damage")

    # Several estimates: the checks above only read the first one, and choosing
    # which estimate to pay is a human decision.
    estimates = [e for e in evidences if e.source_type == "pdf" and "amount_eur" in e.attributes]
    if len(estimates) > 1:
        ids = ", ".join(e.evidence_id for e in estimates)
        issues.append(f"several_estimates: {len(estimates)} repair estimates, a human chooses one [{ids}]")

    issues += fraud.signals

    if fraud.signals:
        status = "inconsistent"
    elif issues:
        status = "ambiguous"
    else:
        status = "consistent"
    return Consistency(status=status, issues=issues)
