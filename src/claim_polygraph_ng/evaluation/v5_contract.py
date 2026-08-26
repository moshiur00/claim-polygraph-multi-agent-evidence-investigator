"""Frozen end-to-end evaluation contract for V5.3."""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from pathlib import Path

from pydantic import Field, model_validator

from claim_polygraph_ng.domain.base import DomainModel


class V5DatasetSplit(StrEnum):
    DEVELOPMENT = "development"
    CALIBRATION = "calibration"
    HELD_OUT = "held_out"


class V5WorkflowVariant(StrEnum):
    DIRECT_SEQUENTIAL = "direct_sequential"
    SINGLE_GENERAL_RESEARCHER = "single_general_researcher"
    NO_CHALLENGER = "no_challenger"
    FULL_SUPERVISED_MULTI_AGENT = "full_supervised_multi_agent"


class V5ThresholdDirection(StrEnum):
    AT_LEAST = "at_least"
    AT_MOST = "at_most"
    EXACTLY = "exactly"


class V5FrozenArtifact(DomainModel):
    path: str = Field(min_length=1, max_length=500)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes: int = Field(ge=1)


class V5SamplingPolicy(DomainModel):
    pilot_case_count: int = Field(ge=40, le=60)
    final_case_count: int = Field(ge=100)
    split_quotas: dict[V5DatasetSplit, int]
    minimum_domains: int = Field(ge=8)
    minimum_origin_families: int = Field(ge=40)
    maximum_cases_per_origin_family: int = Field(ge=1, le=2)
    minimum_label_examples: int = Field(ge=2)
    required_overlapping_slices: dict[str, int]
    pilot_destination: V5DatasetSplit
    random_seed: int = Field(ge=1)
    origin_family_isolation_across_splits: bool
    selection_frozen_before_execution: bool

    @model_validator(mode="after")
    def validate_quotas(self) -> V5SamplingPolicy:
        if set(self.split_quotas) != set(V5DatasetSplit):
            raise ValueError("split quotas must define development, calibration and held_out")
        if sum(self.split_quotas.values()) != self.final_case_count:
            raise ValueError("split quotas must sum to the final case count")
        if self.split_quotas[self.pilot_destination] != self.pilot_case_count:
            raise ValueError("the pilot must exactly populate its declared destination split")
        if any(
            value > self.final_case_count
            for value in self.required_overlapping_slices.values()
        ):
            raise ValueError("an overlapping slice cannot exceed the final case count")
        return self


class V5AnnotationPolicy(DomainModel):
    annotator_identity_template: str = Field(min_length=2, max_length=100)
    distinct_approver_identity_template: str = Field(min_length=2, max_length=100)
    ai_prefill_permitted: bool
    ai_prefill_counts_as_annotation: bool
    exact_claim_spans_required: bool
    exact_evidence_spans_required: bool
    source_origin_family_required: bool
    material_assertion_inventory_required: bool
    expected_review_route_required: bool
    expected_publication_block_required: bool
    numerical_temporal_gold_required_when_applicable: bool
    approval_before_split_freeze_required: bool

    @model_validator(mode="after")
    def validate_independence(self) -> V5AnnotationPolicy:
        if self.annotator_identity_template == self.distinct_approver_identity_template:
            raise ValueError("annotation and distinct approval identities must differ")
        if self.ai_prefill_counts_as_annotation:
            raise ValueError("AI prefill cannot count as human annotation")
        return self


class V5ExecutionBudget(DomainModel):
    stage_v5_3_model_calls: int = Field(ge=0)
    stage_v5_3_search_calls: int = Field(ge=0)
    stage_v5_3_fetch_calls: int = Field(ge=0)
    stage_v5_3_paid_operations: int = Field(ge=0)
    maximum_search_calls_per_case: int = Field(ge=1)
    maximum_model_calls_per_case: int = Field(ge=1)
    maximum_fetch_calls_per_case: int = Field(ge=1)
    maximum_measured_model_cost_per_case_usd: float = Field(gt=0)
    maximum_mean_measured_model_cost_usd: float = Field(gt=0)
    maximum_p95_measured_model_cost_usd: float = Field(gt=0)
    maximum_median_latency_seconds: float = Field(gt=0)
    maximum_p95_latency_seconds: float = Field(gt=0)

    @model_validator(mode="after")
    def validate_zero_cost_freeze(self) -> V5ExecutionBudget:
        if any(
            (
                self.stage_v5_3_model_calls,
                self.stage_v5_3_search_calls,
                self.stage_v5_3_fetch_calls,
                self.stage_v5_3_paid_operations,
            )
        ):
            raise ValueError("V5.3 must remain offline and zero-cost")
        if self.maximum_mean_measured_model_cost_usd > self.maximum_p95_measured_model_cost_usd:
            raise ValueError("mean cost ceiling cannot exceed the p95 ceiling")
        if self.maximum_p95_measured_model_cost_usd > self.maximum_measured_model_cost_per_case_usd:
            raise ValueError("p95 cost ceiling cannot exceed the hard per-case ceiling")
        if self.maximum_median_latency_seconds > self.maximum_p95_latency_seconds:
            raise ValueError("median latency ceiling cannot exceed the p95 ceiling")
        return self


class V5MetricThreshold(DomainModel):
    metric_id: str = Field(pattern=r"^[a-z][a-z0-9_]+$")
    direction: V5ThresholdDirection
    threshold: float = Field(ge=0)
    unit: str = Field(min_length=1, max_length=40)
    population: str = Field(min_length=5, max_length=300)
    definition: str = Field(min_length=10, max_length=700)
    promotion_blocking: bool = True


class V5AblationPolicy(DomainModel):
    variants: tuple[V5WorkflowVariant, ...]
    same_claims_across_variants: bool
    same_provider_and_model_versions: bool
    same_per_case_hard_budgets: bool
    minimum_gain_in_one_research_metric: float = Field(ge=0, le=1)
    eligible_gain_metrics: tuple[str, ...]
    maximum_verdict_macro_f1_regression: float = Field(ge=0, le=1)
    maximum_citation_completeness_regression: float = Field(ge=0, le=1)
    maximum_cost_multiplier: float = Field(ge=1)
    maximum_p95_latency_multiplier: float = Field(ge=1)
    maximum_safety_regressions: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_variants(self) -> V5AblationPolicy:
        if set(self.variants) != set(V5WorkflowVariant):
            raise ValueError("all frozen workflow variants must be present exactly once")
        if len(self.variants) != len(set(self.variants)):
            raise ValueError("workflow variants cannot be duplicated")
        return self


class V5NonReusePolicy(DomainModel):
    prior_phase_cases_are_regression_only: bool
    pilot_cases_may_only_enter_development: bool
    calibration_not_used_for_tuning: bool
    held_out_claims_and_origin_families_are_new: bool
    held_out_opened_once: bool
    held_out_requires_explicit_authorization: bool
    failed_held_out_result_is_preserved: bool
    post_held_out_remediation_requires_new_data: bool


class V5ReleaseBoundary(DomainModel):
    production_lint_paths: tuple[str, ...]
    current_stage_audit_script_linted: bool
    historical_scripts_in_release_lint: bool
    historical_script_cleanup_recorded_as_debt: bool
    zero_byte_v5_copy_is_authoritative: bool
    authoritative_v5_sources: tuple[str, ...]


class V5EvaluationContract(DomainModel):
    contract_id: str = Field(pattern=r"^v5-stage3-evaluation-contract-v1$")
    schema_version: int = 1
    stage: str = Field(pattern=r"^V5\.3$")
    status: str = Field(pattern=r"^frozen$")
    recommendation: str = Field(min_length=20, max_length=700)
    sampling: V5SamplingPolicy
    annotation: V5AnnotationPolicy
    budget: V5ExecutionBudget
    metrics: tuple[V5MetricThreshold, ...]
    ablation: V5AblationPolicy
    non_reuse: V5NonReusePolicy
    release_boundary: V5ReleaseBoundary
    confidence_is_calibrated_probability: bool
    collection_authorized: bool
    evaluation_execution_authorized: bool
    release_artifacts: tuple[V5FrozenArtifact, ...]
    next_stage: str

    @model_validator(mode="after")
    def validate_contract(self) -> V5EvaluationContract:
        metric_ids = [metric.metric_id for metric in self.metrics]
        if len(metric_ids) != len(set(metric_ids)):
            raise ValueError("metric identifiers must be unique")
        required = {
            "verdict_macro_f1",
            "citation_precision",
            "material_citation_completeness",
            "critical_unsupported_publication_block_recall",
            "evidence_family_recall",
            "review_routing_recall",
            "duplicate_paid_operation_count",
        }
        if not required.issubset(metric_ids):
            raise ValueError("the contract omits one or more mandatory promotion metrics")
        if self.confidence_is_calibrated_probability:
            raise ValueError("V5 cannot claim calibrated probability without a separate gate")
        if not self.collection_authorized or self.evaluation_execution_authorized:
            raise ValueError("V5.3 authorizes collection only, not evaluation execution")
        return self


def load_v5_evaluation_contract(path: str | Path) -> V5EvaluationContract:
    return V5EvaluationContract.model_validate_json(Path(path).read_text(encoding="utf-8"))


def verify_v5_evaluation_contract(
    contract: V5EvaluationContract,
    project_root: str | Path,
) -> tuple[str, ...]:
    root = Path(project_root).resolve()
    errors: list[str] = []
    for artifact in contract.release_artifacts:
        candidate = (root / artifact.path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            errors.append(f"path escapes project root: {artifact.path}")
            continue
        if not candidate.is_file():
            errors.append(f"missing artifact: {artifact.path}")
            continue
        if candidate.stat().st_size != artifact.bytes:
            errors.append(f"byte count mismatch: {artifact.path}")
        if hashlib.sha256(candidate.read_bytes()).hexdigest() != artifact.sha256:
            errors.append(f"SHA-256 mismatch: {artifact.path}")
    return tuple(errors)


def write_v5_evaluation_contract(contract: V5EvaluationContract, path: str | Path) -> None:
    Path(path).write_text(
        json.dumps(contract.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )
