"""Guarded development integration for an evaluated reconciliation candidate."""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from claim_polygraph_ng.domain.base import DomainModel
from claim_polygraph_ng.domain.enums import VerdictLabel
from claim_polygraph_ng.domain.publication import AuthoritativePublicationStatus


class ControlledCandidateIntegrationStatus(StrEnum):
    """Whether the candidate passed the bounded development admission checks."""

    ADMITTED = "admitted"
    WITHHELD = "withheld"


class ControlledCandidateIntegrationPolicy(DomainModel):
    """Frozen V5.4p gate authorizing development-only candidate admission."""

    policy_id: Literal["v5-stage4q-controlled-candidate-policy-v1"] = (
        "v5-stage4q-controlled-candidate-policy-v1"
    )
    stage: Literal["V5.4q"] = "V5.4q"
    boundary: Literal["development_only"] = "development_only"
    source_result_id: Literal["v5-stage4p-human-shadow-adjudication-v1"] = (
        "v5-stage4p-human-shadow-adjudication-v1"
    )
    source_result_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_workbook_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_decision: Literal["eligible_for_controlled_candidate_integration"] = (
        "eligible_for_controlled_candidate_integration"
    )
    allowed_algorithm_version: Literal["v5.4l-shadow-v1"] = "v5.4l-shadow-v1"
    promotion_authorized: Literal[False] = False
    external_operations_authorized: Literal[False] = False


class ControlledCandidateIntegrationRecord(DomainModel):
    """Candidate admission recorded without granting authoritative permissions."""

    integration_id: UUID
    investigation_id: UUID
    claim_id: UUID
    source_observation_id: UUID
    policy_id: Literal["v5-stage4q-controlled-candidate-policy-v1"] = (
        "v5-stage4q-controlled-candidate-policy-v1"
    )
    stage: Literal["V5.4q"] = "V5.4q"
    mode: Literal["guarded_development_candidate"] = "guarded_development_candidate"
    status: ControlledCandidateIntegrationStatus
    authoritative_verdict: VerdictLabel
    candidate_recommendation: VerdictLabel | None = None
    authoritative_publication_status: AuthoritativePublicationStatus
    authoritative_review_required: bool
    reason_codes: tuple[str, ...] = Field(min_length=1)
    development_comparison_allowed: bool
    external_operation_count: Literal[0] = 0
    paid_operation_count: Literal[0] = 0
    may_change_authoritative_verdict: Literal[False] = False
    may_change_review_routing: Literal[False] = False
    may_change_publication: Literal[False] = False
    may_mutate_evidence: Literal[False] = False
    may_trigger_paid_operation: Literal[False] = False

    @model_validator(mode="after")
    def validate_admission(self) -> "ControlledCandidateIntegrationRecord":
        admitted = self.status is ControlledCandidateIntegrationStatus.ADMITTED
        if admitted != self.development_comparison_allowed:
            raise ValueError(
                "only admitted candidates may be used in development comparison"
            )
        if admitted != (self.candidate_recommendation is not None):
            raise ValueError("admitted candidates require a candidate recommendation")
        return self
