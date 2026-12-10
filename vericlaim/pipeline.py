"""Deterministic orchestrator: code, not a model, decides which steps run."""

import time
from pathlib import Path

from pydantic import ValidationError

from . import consistency, fraud
from .agents import analyze_attachment, form_agent
from .arbiter import decide
from .citations import enforce_citations
from .contract import clause_evidence, policy_evidence
from .data import Dataset, load_dataset
from .models import AgentError, ClaimForm, Decision, Evidence, EvidenceStore, PipelineError


def run_claim(claim_id: str, dataset: Dataset | None = None) -> tuple[Decision, EvidenceStore | None]:
    dataset = dataset or load_dataset()
    if claim_id not in dataset.claims:
        raise KeyError(f"unknown claim id: {claim_id}")
    return process_claim(dataset.claims[claim_id], dataset)


def process_claim(raw_claim: dict, dataset: Dataset) -> tuple[Decision, EvidenceStore | None]:
    start = time.perf_counter()
    claim_id = str(raw_claim.get("claim_id", "unknown"))

    # 1. Validate the incoming claim.
    try:
        claim = ClaimForm.model_validate(raw_claim)
    except ValidationError as err:
        return _rejected(claim_id, f"invalid claim form ({err.error_count()} error(s))", start), None
    policy = dataset.policies.get(claim.policy_id)
    if policy is None:
        return _rejected(claim_id, f"unknown policy {claim.policy_id}", start), None

    # 2. Specialists turn each input into evidence.
    errors: list[PipelineError] = []
    evidences = form_agent(claim) + policy_evidence(policy)
    for attachment in claim.attachments:
        try:
            evidences += _with_unique_ids(analyze_attachment((dataset.path / attachment).resolve()), evidences)
        except AgentError as err:
            errors.append(PipelineError(
                state=err.state, stage=f"attachment {Path(attachment).name}", message=str(err)))

    # 3. Contract clauses, fraud signals, consistency audit.
    evidences += clause_evidence(claim.incident.type, dataset.clauses)
    fraud_result = fraud.assess(evidences)
    store = EvidenceStore(
        claim_id=claim.claim_id,
        evidences=evidences,
        fraud=fraud_result,
        consistency=consistency.audit(evidences, fraud_result),
    )

    # 4. Blind arbiter, then the citation check.
    decision = enforce_citations(decide(store), store)
    decision = decision.model_copy(update={
        "errors": [*errors, *decision.errors],
        "latency_ms": _elapsed_ms(start),
    })
    return decision, store


def _with_unique_ids(new: list[Evidence], existing: list[Evidence]) -> list[Evidence]:
    """Suffix evidence ids that are already taken.

    A second repair estimate gets ev-pdf-estimate-amount-2, the same photo
    attached twice gets ev-image-...-2, and so on.
    """
    taken = {e.evidence_id for e in existing}
    result = []
    for evidence in new:
        evidence_id, n = evidence.evidence_id, 2
        while evidence_id in taken:
            evidence_id, n = f"{evidence.evidence_id}-{n}", n + 1
        taken.add(evidence_id)
        result.append(evidence.model_copy(update={"evidence_id": evidence_id}))
    return result


def _rejected(claim_id: str, message: str, start: float) -> Decision:
    return Decision(
        claim_id=claim_id,
        decision="undetermined",
        route="human_review",
        fraud_score=0.0,
        fraud_risk="unknown",
        fraud_signals=[],
        citations=[],
        confidence=0.0,
        explanation=f"Claim rejected at validation: {message}.",
        errors=[PipelineError(state="invalid_input", stage="validation", message=message)],
        latency_ms=_elapsed_ms(start),
    )


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)
