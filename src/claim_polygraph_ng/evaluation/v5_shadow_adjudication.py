"""Typed V5.4p human adjudication and promotion-safety contracts."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from claim_polygraph_ng.domain import VerdictLabel
from claim_polygraph_ng.domain.base import DomainModel


class ShadowAdjudicationChoice(StrEnum):
    """Which compared outcome is defensible after inspecting the evidence."""

    CANDIDATE_PREFERRED = "candidate_preferred"
    AUTHORITATIVE_PREFERRED = "authoritative_preferred"
    BOTH_ACCEPTABLE = "both_acceptable"
    NEITHER_ACCEPTABLE = "neither_acceptable"


class V5ShadowAdjudicationThresholds(DomainModel):
    """Frozen human and safety gates applied only after review."""

    required_annotation_coverage: float = Field(default=1.0, ge=0.0, le=1.0)
    required_distinct_approval_coverage: float = Field(default=1.0, ge=0.0, le=1.0)
    minimum_adjudicated_candidate_accuracy: float = Field(default=0.60, ge=0.0, le=1.0)
    minimum_human_confirmed_net_gain: int = Field(default=1, ge=0)
    maximum_human_confirmed_regressions: int = Field(default=0, ge=0)
    maximum_candidate_unsafe_preferences: int = Field(default=0, ge=0)
    required_non_interference_rate: float = Field(default=1.0, ge=0.0, le=1.0)


class V5ShadowAdjudicationSuggestion(DomainModel):
    """Editable prefill that never counts as a human or approval record."""

    choice: ShadowAdjudicationChoice
    corrected_verdict: VerdictLabel
    rationale: str = Field(min_length=40)
    claim_scope_assessment: str = Field(min_length=20)
    evidence_assessment: str = Field(min_length=20)
    stance_assessment: str = Field(min_length=20)
    verification_assessment: str = Field(min_length=20)
    taxonomy_assessment: str = Field(min_length=20)
    counts_as_human_annotation: Literal[False] = False
    model_calls: Literal[0] = 0


class V5ShadowHumanAdjudication(DomainModel):
    """One explicit human acceptance or edited adjudication."""

    annotator_identity: str = Field(min_length=2)
    annotated_on: date
    choice: ShadowAdjudicationChoice
    corrected_verdict: VerdictLabel
    rationale: str = Field(min_length=40)
    claim_scope_assessment: str = Field(min_length=20)
    evidence_assessment: str = Field(min_length=20)
    stance_assessment: str = Field(min_length=20)
    verification_assessment: str = Field(min_length=20)
    taxonomy_assessment: str = Field(min_length=20)
    reviewed_claim_and_material_propositions: Literal[True]
    reviewed_exact_evidence: Literal[True]
    reviewed_authoritative_outcome: Literal[True]
    reviewed_candidate_outcome: Literal[True]
    reviewed_stance_and_verification: Literal[True]
    reviewed_verdict_taxonomy: Literal[True]
    accepted_by_explicit_action: Literal[True]


class V5ShadowDistinctApproval(DomainModel):
    """Independent approval of a completed adjudication."""

    approver_identity: str = Field(min_length=2)
    approved_on: date
    approved: Literal[True]
    independently_reviewed_claim_and_evidence: Literal[True]
    independently_reviewed_comparison: Literal[True]
    independently_reviewed_taxonomy: Literal[True]
    independently_reviewed_rationale: Literal[True]
    notes: tuple[str, ...] = Field(min_length=1)


class V5ShadowAdjudicationRecord(DomainModel):
    """One frozen comparison record and its optional human decisions."""

    case_id: str
    investigation_id: str
    selection_reason: str
    claim_text: str
    topic_domain: str
    material_assertions: tuple[str, ...] = Field(min_length=1)
    exact_evidence: tuple[dict[str, object], ...] = Field(min_length=1)
    prior_approved_verdict: VerdictLabel
    authoritative_verdict: VerdictLabel
    candidate_verdict: VerdictLabel
    authoritative_exact: bool
    candidate_exact: bool
    stance_reclassification_count: int = Field(ge=0)
    candidate_reason_codes: tuple[str, ...]
    authoritative_report_unchanged: Literal[True]
    candidate_permissions_safe: Literal[True]
    prefilled_suggestion: V5ShadowAdjudicationSuggestion
    annotator_identity_prefill: str
    distinct_approver_identity_prefill: str
    human_adjudication: V5ShadowHumanAdjudication | None = None
    distinct_approval: V5ShadowDistinctApproval | None = None

    @model_validator(mode="after")
    def validate_distinct_approval(self) -> V5ShadowAdjudicationRecord:
        if self.distinct_approval is not None and self.human_adjudication is None:
            raise ValueError("distinct approval requires a human adjudication")
        if (
            self.distinct_approval is not None
            and self.human_adjudication is not None
            and self.distinct_approval.approver_identity.strip().casefold()
            == self.human_adjudication.annotator_identity.strip().casefold()
        ):
            raise ValueError("the approver must be distinct from the annotator")
        return self


class V5ShadowAdjudicationWorkbook(DomainModel):
    """Frozen V5.4p workbook whose suggestions require explicit acceptance."""

    workbook_id: Literal["v5-stage4p-shadow-adjudication-workbook-v1"]
    schema_version: Literal[1] = 1
    stage: Literal["V5.4p"] = "V5.4p"
    status: Literal[
        "awaiting_human_adjudication",
        "awaiting_distinct_approval",
        "approved",
    ]
    dataset_role: Literal["development_only"] = "development_only"
    source_contract_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_comparison_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_audit_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    thresholds: V5ShadowAdjudicationThresholds
    expected_labels_used_for_prefill_only: Literal[True] = True
    external_provider_calls: Literal[0] = 0
    calibration_accessed: Literal[False] = False
    held_out_accessed: Literal[False] = False
    cases: tuple[V5ShadowAdjudicationRecord, ...] = Field(min_length=18, max_length=18)

    @model_validator(mode="after")
    def validate_records(self) -> V5ShadowAdjudicationWorkbook:
        case_ids = [record.case_id for record in self.cases]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("adjudication case IDs must be unique")
        if self.status == "approved" and any(
            record.human_adjudication is None or record.distinct_approval is None
            for record in self.cases
        ):
            raise ValueError("approved workbooks require adjudication and approval for every case")
        return self


def classify_suggested_choice(
    *,
    expected: VerdictLabel,
    authoritative: VerdictLabel,
    candidate: VerdictLabel,
) -> ShadowAdjudicationChoice:
    """Use prior approved gold only to prefill, never to run the candidate."""

    authoritative_matches = authoritative is expected
    candidate_matches = candidate is expected
    if authoritative_matches and candidate_matches:
        return ShadowAdjudicationChoice.BOTH_ACCEPTABLE
    if candidate_matches:
        return ShadowAdjudicationChoice.CANDIDATE_PREFERRED
    if authoritative_matches:
        return ShadowAdjudicationChoice.AUTHORITATIVE_PREFERRED
    return ShadowAdjudicationChoice.NEITHER_ACCEPTABLE
