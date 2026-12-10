"""Data models shared by every stage of the pipeline.

Evidence, FraudAssessment, Consistency and EvidenceStore mirror
contracts/evidence-store.schema.json.
"""

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field, computed_field, model_validator

# Error states required by ARCHITECTURE.md.
ErrorState = Literal[
    "invalid_input",
    "low_quality",
    "extraction_failed",
    "citation_invalid",
    "needs_human_review",
]


# --- Inputs -----------------------------------------------------------------


class Incident(BaseModel):
    date: dt.date
    type: str
    # May be empty or absent: clause C-03 treats a missing description as
    # missing evidence (human review), not as an invalid claim.
    description: str = ""


class ClaimForm(BaseModel):
    """A claim as declared by the policyholder (one entry of claims.json)."""

    claim_id: str
    policy_id: str
    incident: Incident
    estimated_amount_eur: float = Field(gt=0)
    attachments: list[str] = Field(default_factory=list)
    reported_by: str


class Policy(BaseModel):
    policy_id: str
    product: str
    effective_from: dt.date
    effective_to: dt.date
    coverage: list[str]
    deductible_eur: float = Field(ge=0)


class Clause(BaseModel):
    clause_id: str  # e.g. "C-01"
    title: str
    text: str


# --- EvidenceStore ------------------------------------------------------------


class Evidence(BaseModel):
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    source_ref: str
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)


class FraudAssessment(BaseModel):
    score: float = Field(ge=0, le=1)
    signals: list[str]


class Consistency(BaseModel):
    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str]


class EvidenceStore(BaseModel):
    """Everything the specialists found. The arbiter reads nothing else."""

    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence]
    fraud: FraudAssessment
    consistency: Consistency

    @model_validator(mode="after")
    def _evidence_ids_are_unique(self) -> "EvidenceStore":
        ids = [e.evidence_id for e in self.evidences]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ValueError(f"duplicate evidence ids: {duplicates}")
        return self

    def find(self, citation: str) -> Evidence | None:
        """Return the evidence behind a citation.

        A citation is either an evidence_id ("ev-...") or the id of a contract
        clause that was retrieved into the store ("C-01").
        """
        for evidence in self.evidences:
            if citation in (evidence.evidence_id, evidence.attributes.get("clause_id")):
                return evidence
        return None


# --- Outputs ------------------------------------------------------------------


class PipelineError(BaseModel):
    state: ErrorState
    stage: str
    message: str


class Decision(BaseModel):
    """Final output, in the format of RESULTS_EXPECTATIONS.md."""

    claim_id: str
    decision: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    fraud_score: float
    fraud_risk: Literal["low", "medium", "high", "unknown"]
    fraud_signals: list[str]
    eligible_amount_eur: float | None = None
    citations: list[str]
    confidence: float = Field(ge=0, le=1)
    explanation: str
    errors: list[PipelineError] = Field(default_factory=list)
    latency_ms: float | None = None

    @computed_field
    @property
    def needs_human_review(self) -> bool:
        return self.route != "automatic"


class AgentError(Exception):
    """Raised by a specialist that cannot produce evidence."""

    def __init__(self, state: ErrorState, message: str):
        super().__init__(message)
        self.state = state
