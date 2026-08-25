"""Observational-only reconciliation artifacts used during controlled promotion."""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from claim_polygraph_ng.domain.argument import ArgumentLedger
from claim_polygraph_ng.domain.base import DomainModel
from claim_polygraph_ng.domain.enums import EvidenceStance, VerdictLabel
from claim_polygraph_ng.domain.publication import AuthoritativePublicationStatus


class ShadowReconciliationStatus(StrEnum):
    """Whether the candidate path could be evaluated inside its frozen scope."""

    EVALUATED = "evaluated"
    NOT_EVALUABLE = "not_evaluable"


class ShadowStanceObservation(DomainModel):
    """Side-by-side persisted and candidate stance for one evidence item."""

    evidence_id: UUID
    original_stance: EvidenceStance
    candidate_stance: EvidenceStance
    lexical_coverage: float = Field(ge=0.0, le=1.0)
    polarity_aligned: bool
    numerical_conflict: bool
    reason_codes: tuple[str, ...] = ()


class ShadowReconciliationObservation(DomainModel):
    """A non-authoritative candidate recorded beside the current outcome.

    The literal safeguard fields make it impossible to deserialize an artifact
    that claims permission to affect verdict, publication, or review routing.
    """

    observation_id: UUID
    investigation_id: UUID
    claim_id: UUID
    algorithm_version: Literal["v5.4l-shadow-v1"] = "v5.4l-shadow-v1"
    mode: Literal["observational_only"] = "observational_only"
    status: ShadowReconciliationStatus
    authoritative_verdict: VerdictLabel
    candidate_verdict: VerdictLabel | None = None
    verdict_changed: bool
    authoritative_publication_status: AuthoritativePublicationStatus
    authoritative_review_required: bool
    proposition_source: Literal["authoritative_argument_ledger"] = (
        "authoritative_argument_ledger"
    )
    proposition_count: int = Field(ge=1)
    evidence_count: int = Field(ge=0)
    stance_reclassification_count: int = Field(ge=0)
    stance_observations: tuple[ShadowStanceObservation, ...] = ()
    candidate_argument_ledger: ArgumentLedger | None = None
    reason_codes: tuple[str, ...] = Field(min_length=1)
    may_change_verdict: Literal[False] = False
    may_change_publication: Literal[False] = False
    may_change_review_routing: Literal[False] = False

    @model_validator(mode="after")
    def validate_candidate_state(self) -> "ShadowReconciliationObservation":
        evaluated = self.status is ShadowReconciliationStatus.EVALUATED
        if evaluated != (self.candidate_verdict is not None):
            raise ValueError("evaluated shadow observations require a candidate verdict")
        if evaluated != (self.candidate_argument_ledger is not None):
            raise ValueError("evaluated shadow observations require a candidate ledger")
        expected_changed = bool(
            self.candidate_verdict is not None
            and self.candidate_verdict is not self.authoritative_verdict
        )
        if self.verdict_changed != expected_changed:
            raise ValueError("verdict_changed must match the side-by-side labels")
        if self.stance_reclassification_count != sum(
            item.original_stance is not item.candidate_stance
            for item in self.stance_observations
        ):
            raise ValueError("stance_reclassification_count must match the trace")
        return self
