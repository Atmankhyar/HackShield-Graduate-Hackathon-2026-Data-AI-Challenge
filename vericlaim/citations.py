"""Citation check: every id the arbiter cites must exist in the EvidenceStore."""

from .models import Decision, EvidenceStore, PipelineError


def invalid_citations(decision: Decision, store: EvidenceStore) -> list[str]:
    return [c for c in decision.citations if store.find(c) is None]


def enforce_citations(decision: Decision, store: EvidenceStore) -> Decision:
    """Reject a decision that cites nothing or cites unknown evidence.

    The rejection stays visible in `errors` and the claim goes to a human.
    """
    bad = invalid_citations(decision, store)
    if decision.citations and not bad:
        return decision

    reason = f"unknown citations {bad}" if bad else "no citations"
    error = PipelineError(
        state="citation_invalid",
        stage="arbiter",
        message=f"Rejected arbiter output ({reason}). "
                f"It proposed '{decision.decision}' with route '{decision.route}'.",
    )
    return decision.model_copy(update={
        "decision": "undetermined",
        "route": "human_review",
        "eligible_amount_eur": None,
        "confidence": 0.0,
        "citations": [c for c in decision.citations if c not in bad],
        "explanation": f"Arbiter output rejected: {reason}. Sent to human review.",
        "errors": [*decision.errors, error],
    })
