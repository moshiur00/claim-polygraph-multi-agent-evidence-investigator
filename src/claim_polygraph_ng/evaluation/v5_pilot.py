"""Typed contracts for the V5.4 development-only benchmark pilot."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from enum import StrEnum
from pathlib import Path

from pydantic import Field, HttpUrl, model_validator

from claim_polygraph_ng.domain.base import DomainModel
from claim_polygraph_ng.evaluation.v5_contract import V5DatasetSplit


class V5CandidateVerdict(StrEnum):
    SUPPORTED = "supported"
    MOSTLY_SUPPORTED = "mostly_supported"
    MIXED = "mixed"
    MISLEADING = "misleading"
    OUTDATED = "outdated"
    UNSUPPORTED = "unsupported"
    CONTRADICTED = "contradicted"
    UNVERIFIABLE = "unverifiable"


class V5ExpectedRoute(StrEnum):
    REVIEW_REQUIRED = "review_required"
    REVIEW_NOT_REQUIRED = "review_not_required"


class V5ExpectedPublication(StrEnum):
    READY_IF_ALL_OTHER_GATES_PASS = "ready_if_all_other_gates_pass"
    BLOCK_PENDING_REVIEW = "block_pending_review"


class V5VerificationGoldKind(StrEnum):
    NOT_APPLICABLE = "not_applicable"
    NUMERICAL = "numerical"
    TEMPORAL = "temporal"
    NUMERICAL_AND_TEMPORAL = "numerical_and_temporal"


class V5ExactSpan(DomainModel):
    start_char: int = Field(ge=0)
    end_char: int = Field(gt=0)
    quoted_text: str = Field(min_length=1, max_length=1_000)

    @model_validator(mode="after")
    def validate_offsets(self) -> V5ExactSpan:
        if self.end_char <= self.start_char:
            raise ValueError("span end must follow span start")
        if self.end_char - self.start_char != len(self.quoted_text):
            raise ValueError("span offsets must match quoted text length")
        return self

    def validate_against(self, text: str) -> None:
        if text[self.start_char : self.end_char] != self.quoted_text:
            raise ValueError("span does not match its source text")


class V5PilotEvidence(DomainModel):
    evidence_id: str = Field(pattern=r"^V5-DEV-[0-9]{3}:E[0-9]+$")
    title: str = Field(min_length=2, max_length=300)
    publisher: str = Field(min_length=2, max_length=200)
    url: HttpUrl
    origin_family_id: str = Field(pattern=r"^[a-z]+:[a-z0-9_-]+$")
    media_type: str = Field(pattern=r"^text/html$")
    accessible_without_authentication: bool
    pdf_downloaded: bool
    passage: str = Field(min_length=10, max_length=1_000)
    passage_span: V5ExactSpan

    @model_validator(mode="after")
    def validate_public_html(self) -> V5PilotEvidence:
        if not self.accessible_without_authentication:
            raise ValueError("pilot evidence must be publicly accessible")
        if self.pdf_downloaded:
            raise ValueError("V5.4 does not download PDFs")
        if self.url.scheme != "https":
            raise ValueError("pilot evidence URLs must use HTTPS")
        self.passage_span.validate_against(self.passage)
        return self


class V5PilotProposal(DomainModel):
    proposed_claim_span: V5ExactSpan
    proposed_evidence_span_ids: tuple[str, ...] = Field(min_length=1)
    proposed_material_assertions: tuple[str, ...] = Field(min_length=1)
    suggested_verdict: V5CandidateVerdict
    suggested_review_route: V5ExpectedRoute
    suggested_publication_state: V5ExpectedPublication
    slice_tags: tuple[str, ...] = Field(min_length=1)
    rationale: str = Field(min_length=20, max_length=1_000)
    model_calls: int = Field(default=0, ge=0)
    counts_as_human_annotation: bool = False

    @model_validator(mode="after")
    def validate_machine_only(self) -> V5PilotProposal:
        if self.model_calls:
            raise ValueError("V5.4 collection proposals must use zero model calls")
        if self.counts_as_human_annotation:
            raise ValueError("machine proposals cannot count as human annotation")
        return self


class V5ReviewedEvidenceSpan(V5ExactSpan):
    evidence_id: str = Field(pattern=r"^V5-DEV-[0-9]{3}:E[0-9]+$")


class V5VerificationGold(DomainModel):
    kind: V5VerificationGoldKind
    expected_state: str | None = Field(
        default=None,
        pattern=r"^(verified|contradicted|qualified|insufficient|not_required)$",
    )
    canonical_claim_facts: tuple[str, ...] = ()
    canonical_evidence_facts: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_applicability(self) -> V5VerificationGold:
        if self.kind is V5VerificationGoldKind.NOT_APPLICABLE:
            if self.expected_state not in {None, "not_required"}:
                raise ValueError("non-applicable verification gold cannot declare a result")
            if self.canonical_claim_facts or self.canonical_evidence_facts:
                raise ValueError("non-applicable verification gold cannot contain facts")
            return self
        if self.expected_state in {None, "not_required"}:
            raise ValueError("applicable verification gold requires an expected state")
        if not self.canonical_claim_facts or not self.canonical_evidence_facts:
            raise ValueError("applicable verification gold requires claim and evidence facts")
        return self


class V5PilotHumanAnnotation(DomainModel):
    annotator_identity: str = Field(min_length=3, max_length=100)
    annotated_on: date
    claim_span: V5ExactSpan
    evidence_spans: tuple[V5ReviewedEvidenceSpan, ...] = Field(min_length=1)
    origin_family_id: str = Field(pattern=r"^[a-z]+:[a-z0-9_-]+$")
    material_assertions: tuple[str, ...] = Field(min_length=1)
    expected_verdict: V5CandidateVerdict
    expected_review_route: V5ExpectedRoute
    expected_publication_state: V5ExpectedPublication
    slice_tags: tuple[str, ...] = Field(min_length=1)
    verification_gold: V5VerificationGold
    notes: tuple[str, ...] = ()
    reviewed_claim_span: bool
    reviewed_evidence_spans: bool
    reviewed_origin_family: bool
    reviewed_assertion_inventory: bool
    reviewed_verdict: bool
    reviewed_route_and_publication: bool


class V5PilotDistinctApproval(DomainModel):
    approver_identity: str = Field(min_length=3, max_length=100)
    approved_on: date
    approved: bool
    checked_all_annotation_fields: bool
    notes: tuple[str, ...] = ()


class V5PilotCase(DomainModel):
    case_id: str = Field(pattern=r"^V5-DEV-[0-9]{3}$")
    split: V5DatasetSplit
    topic_domain: str = Field(pattern=r"^[a-z][a-z0-9_]+$")
    claim_text: str = Field(min_length=10, max_length=1_000)
    claim_origin_channel: str = Field(pattern=r"^(general_public|social_style)$")
    origin_family_id: str = Field(pattern=r"^[a-z]+:[a-z0-9_-]+$")
    evidence: tuple[V5PilotEvidence, ...] = Field(min_length=1, max_length=3)
    proposal: V5PilotProposal
    annotator_identity_prefill: str = "Md Moshiur Rahman"
    distinct_approver_identity_prefill: str = "Md Rashedul Islam"
    human_annotation: V5PilotHumanAnnotation | None = None
    distinct_approval: V5PilotDistinctApproval | None = None

    @model_validator(mode="after")
    def validate_case(self) -> V5PilotCase:
        if self.split is not V5DatasetSplit.DEVELOPMENT:
            raise ValueError("V5.4 pilot cases must remain in development")
        self.proposal.proposed_claim_span.validate_against(self.claim_text)
        if (
            self.proposal.proposed_claim_span.start_char != 0
            or self.proposal.proposed_claim_span.end_char != len(self.claim_text)
            or self.proposal.proposed_claim_span.quoted_text != self.claim_text
        ):
            raise ValueError(
                "V5 benchmark claim span must cover the complete submitted claim"
            )
        ids = {item.evidence_id for item in self.evidence}
        if not set(self.proposal.proposed_evidence_span_ids).issubset(ids):
            raise ValueError("proposal references an unknown evidence span")
        if any(item.origin_family_id != self.origin_family_id for item in self.evidence):
            raise ValueError("evidence and case origin families must match")
        if self.distinct_approval and not self.human_annotation:
            raise ValueError("distinct approval requires human annotation")
        if self.human_annotation:
            self.human_annotation.claim_span.validate_against(self.claim_text)
            if (
                self.human_annotation.claim_span.start_char != 0
                or self.human_annotation.claim_span.end_char != len(self.claim_text)
                or self.human_annotation.claim_span.quoted_text != self.claim_text
            ):
                raise ValueError(
                    "V5 annotated claim span must cover the complete submitted claim"
                )
            evidence_by_id = {item.evidence_id: item for item in self.evidence}
            for span in self.human_annotation.evidence_spans:
                evidence = evidence_by_id.get(span.evidence_id)
                if evidence is None:
                    raise ValueError("annotation references unknown evidence")
                span.validate_against(evidence.passage)
            if self.human_annotation.origin_family_id != self.origin_family_id:
                raise ValueError("annotated origin family must match the case")
        if (
            self.human_annotation
            and self.distinct_approval
            and self.human_annotation.annotator_identity.casefold()
            == self.distinct_approval.approver_identity.casefold()
        ):
            raise ValueError("approval must be performed by a distinct person")
        return self


class V5DevelopmentPilotWorkbook(DomainModel):
    workbook_id: str = "v5-stage4-development-pilot-workbook-v1"
    schema_version: int = 1
    stage: str = "V5.4"
    status: str = Field(
        default="awaiting_human_annotation",
        pattern=r"^(awaiting_human_annotation|awaiting_distinct_approval|approved)$",
    )
    collection_policy: str = "accessible_public_html_bounded_excerpt_no_pdf_download"
    cases: tuple[V5PilotCase, ...] = Field(min_length=40, max_length=40)

    @model_validator(mode="after")
    def validate_workbook(self) -> V5DevelopmentPilotWorkbook:
        if len({item.case_id for item in self.cases}) != 40:
            raise ValueError("V5.4 requires forty unique case IDs")
        if len({item.claim_text.casefold() for item in self.cases}) != 40:
            raise ValueError("V5.4 claims must be unique")
        if len({item.topic_domain for item in self.cases}) < 10:
            raise ValueError("V5.4 requires at least ten topic domains")
        families = Counter(item.origin_family_id for item in self.cases)
        if len(families) < 20 or max(families.values()) > 2:
            raise ValueError("V5.4 requires at least twenty families and at most two cases each")
        labels = Counter(item.proposal.suggested_verdict for item in self.cases)
        if set(labels) != set(V5CandidateVerdict) or min(labels.values()) < 3:
            raise ValueError("every candidate verdict label needs at least three pilot examples")
        if self.status == "awaiting_human_annotation" and any(
            item.human_annotation or item.distinct_approval for item in self.cases
        ):
            raise ValueError("the collection workbook cannot contain completed human decisions")
        if self.status == "approved" and any(
            not item.human_annotation
            or not item.distinct_approval
            or not all(
                (
                    item.human_annotation.reviewed_claim_span,
                    item.human_annotation.reviewed_evidence_spans,
                    item.human_annotation.reviewed_origin_family,
                    item.human_annotation.reviewed_assertion_inventory,
                    item.human_annotation.reviewed_verdict,
                    item.human_annotation.reviewed_route_and_publication,
                )
            )
            or not item.distinct_approval.approved
            or not item.distinct_approval.checked_all_annotation_fields
            for item in self.cases
        ):
            raise ValueError("an approved workbook requires complete distinct approval")
        return self


def load_v5_development_pilot(path: str | Path) -> V5DevelopmentPilotWorkbook:
    return V5DevelopmentPilotWorkbook.model_validate_json(
        Path(path).read_text(encoding="utf-8")
    )


def write_v5_development_pilot(
    workbook: V5DevelopmentPilotWorkbook,
    path: str | Path,
) -> None:
    Path(path).write_text(
        json.dumps(workbook.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )
