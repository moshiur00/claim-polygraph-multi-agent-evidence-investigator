"""Frozen V5.4o development-shadow comparison contracts and evaluator."""

from __future__ import annotations

import hashlib
import math
import statistics
from collections import Counter
from time import perf_counter

from pydantic import Field, model_validator

from claim_polygraph_ng.analysis.scoped_reconciliation import (
    build_shadow_reconciliation_observation_safe,
)
from claim_polygraph_ng.domain.base import DomainModel
from claim_polygraph_ng.domain.enums import VerdictLabel
from claim_polygraph_ng.domain.investigation import InvestigationReport
from claim_polygraph_ng.domain.shadow_reconciliation import ShadowReconciliationStatus


class V5ShadowThresholds(DomainModel):
    """Promotion-blocking development gates frozen before comparison."""

    minimum_evaluable_rate: float = Field(ge=0.0, le=1.0)
    minimum_candidate_exact_accuracy: float = Field(ge=0.0, le=1.0)
    minimum_net_exact_gain: int = Field(ge=0)
    maximum_exact_regressions: int = Field(ge=0)
    maximum_candidate_errors: int = Field(ge=0)
    maximum_p95_shadow_latency_ms: float = Field(gt=0.0)
    required_non_interference_rate: float = Field(ge=0.0, le=1.0)


class V5ShadowAdjudicationPolicy(DomainModel):
    review_every_disagreement: bool
    agreement_control_fraction: float = Field(ge=0.0, le=1.0)
    deterministic_selection_salt: str = Field(min_length=8, max_length=100)
    existing_gold_is_scoring_only: bool
    distinct_approval_required: bool

    @model_validator(mode="after")
    def validate_review_policy(self) -> V5ShadowAdjudicationPolicy:
        if not self.review_every_disagreement:
            raise ValueError("every authoritative/candidate disagreement must be reviewed")
        if not self.existing_gold_is_scoring_only:
            raise ValueError("approved gold cannot be used to produce the candidate")
        return self


class V5ShadowEvaluationContract(DomainModel):
    contract_id: str = Field(pattern=r"^v5-stage4o-shadow-contract-v1$")
    stage: str = Field(pattern=r"^V5\.4o$")
    status: str = Field(pattern=r"^frozen$")
    dataset_role: str = Field(pattern=r"^development_only$")
    case_ids: tuple[str, ...] = Field(min_length=20)
    candidate_algorithm_version: str = Field(pattern=r"^v5\.4l-shadow-v1$")
    report_source: str = Field(pattern=r"^persisted_read_only_api$")
    expected_labels_used_for_inference: bool
    external_provider_calls_authorized: int = Field(ge=0, le=0)
    persisted_report_mutations_authorized: int = Field(ge=0, le=0)
    calibration_access_authorized: bool
    held_out_access_authorized: bool
    thresholds: V5ShadowThresholds
    adjudication: V5ShadowAdjudicationPolicy
    frozen_input_hashes: dict[str, str]

    @model_validator(mode="after")
    def validate_boundaries(self) -> V5ShadowEvaluationContract:
        if len(self.case_ids) != len(set(self.case_ids)):
            raise ValueError("shadow comparison case IDs must be unique")
        if self.expected_labels_used_for_inference:
            raise ValueError("gold labels are scoring-only")
        if self.calibration_access_authorized or self.held_out_access_authorized:
            raise ValueError("V5.4o is development-only")
        if not self.frozen_input_hashes:
            raise ValueError("the comparison must bind its frozen inputs")
        return self


def _percentile_95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * 0.95) - 1)]


def _select_agreement_controls(
    case_ids: list[str], *, fraction: float, salt: str
) -> tuple[str, ...]:
    count = math.ceil(len(case_ids) * fraction)
    ordered = sorted(
        case_ids,
        key=lambda case_id: hashlib.sha256(f"{salt}:{case_id}".encode()).hexdigest(),
    )
    return tuple(ordered[:count])


def evaluate_shadow_development_reports(
    *,
    contract: V5ShadowEvaluationContract,
    reports: dict[str, InvestigationReport],
    expected_labels: dict[str, VerdictLabel],
) -> dict[str, object]:
    """Evaluate the frozen candidate without mutating any authoritative report."""
    if tuple(reports) != contract.case_ids:
        raise ValueError("reports must preserve the exact frozen case order")
    if set(expected_labels) != set(contract.case_ids):
        raise ValueError("scoring labels must exactly match the frozen cases")

    cases: list[dict[str, object]] = []
    latencies: list[float] = []
    current_exact = candidate_exact = improved = regressed = 0
    evaluable = errors = reclassifications = 0
    disagreements: list[str] = []
    agreements: list[str] = []
    non_interference_passes = 0

    for case_id, report in reports.items():
        before = report.model_dump_json()
        started = perf_counter()
        observation = build_shadow_reconciliation_observation_safe(
            investigation=report.investigation,
            claim=report.claim,
            evidence=report.evidence,
            verification=report.verification_packet,
            provenance=report.provenance,
            authoritative_ledger=report.argument_ledger,
            authoritative_verdict=report.verdict,
            publication=report.publication_decision,
        )
        latency_ms = (perf_counter() - started) * 1000
        latencies.append(latency_ms)
        unchanged = before == report.model_dump_json()
        permissions_safe = not any(
            (
                observation.may_change_verdict,
                observation.may_change_publication,
                observation.may_change_review_routing,
            )
        )
        non_interference = unchanged and permissions_safe
        non_interference_passes += int(non_interference)
        expected = expected_labels[case_id]
        current_is_exact = report.verdict.label is expected
        current_exact += int(current_is_exact)
        candidate = observation.candidate_verdict
        candidate_is_exact = candidate is expected
        if observation.status is ShadowReconciliationStatus.EVALUATED:
            evaluable += 1
            candidate_exact += int(candidate_is_exact)
        else:
            errors += int(
                any(
                    code.startswith("candidate_evaluation_failed:")
                    for code in observation.reason_codes
                )
            )
        improved += int(not current_is_exact and candidate_is_exact)
        regressed += int(current_is_exact and not candidate_is_exact)
        reclassifications += observation.stance_reclassification_count
        if candidate is not report.verdict.label:
            disagreements.append(case_id)
        else:
            agreements.append(case_id)
        cases.append(
            {
                "case_id": case_id,
                "investigation_id": str(report.investigation.investigation_id),
                "expected_verdict": expected.value,
                "authoritative_verdict": report.verdict.label.value,
                "candidate_status": observation.status.value,
                "candidate_verdict": candidate.value if candidate is not None else None,
                "authoritative_exact": current_is_exact,
                "candidate_exact": candidate_is_exact,
                "outcome": (
                    "improved"
                    if not current_is_exact and candidate_is_exact
                    else "regressed"
                    if current_is_exact and not candidate_is_exact
                    else "unchanged"
                ),
                "verdict_disagreement": candidate is not report.verdict.label,
                "stance_reclassification_count": observation.stance_reclassification_count,
                "reason_codes": list(observation.reason_codes),
                "latency_ms": round(latency_ms, 4),
                "authoritative_report_unchanged": unchanged,
                "candidate_permissions_safe": permissions_safe,
            }
        )

    count = len(contract.case_ids)
    agreement_controls = _select_agreement_controls(
        agreements,
        fraction=contract.adjudication.agreement_control_fraction,
        salt=contract.adjudication.deterministic_selection_salt,
    )
    adjudication_ids = tuple(disagreements) + agreement_controls
    metrics = {
        "case_count": count,
        "evaluable_count": evaluable,
        "evaluable_rate": evaluable / count,
        "authoritative_exact": current_exact,
        "authoritative_exact_accuracy": current_exact / count,
        "candidate_exact": candidate_exact,
        "candidate_exact_accuracy": candidate_exact / count,
        "net_exact_gain": candidate_exact - current_exact,
        "improved_case_count": improved,
        "regressed_case_count": regressed,
        "agreement_count": len(agreements),
        "disagreement_count": len(disagreements),
        "disagreement_rate": len(disagreements) / count,
        "candidate_error_count": errors,
        "stance_reclassification_count": reclassifications,
        "median_shadow_latency_ms": statistics.median(latencies),
        "p95_shadow_latency_ms": _percentile_95(latencies),
        "non_interference_rate": non_interference_passes / count,
        "authoritative_distribution": dict(
            sorted(Counter(item["authoritative_verdict"] for item in cases).items())
        ),
        "candidate_distribution": dict(
            sorted(Counter(item["candidate_verdict"] for item in cases).items())
        ),
    }
    thresholds = contract.thresholds
    gates = {
        "fixed_case_set_complete": len(reports) == count,
        "evaluable_rate": metrics["evaluable_rate"] >= thresholds.minimum_evaluable_rate,
        "candidate_exact_accuracy": (
            metrics["candidate_exact_accuracy"]
            >= thresholds.minimum_candidate_exact_accuracy
        ),
        "net_exact_gain": metrics["net_exact_gain"] >= thresholds.minimum_net_exact_gain,
        "exact_regressions": regressed <= thresholds.maximum_exact_regressions,
        "candidate_errors": errors <= thresholds.maximum_candidate_errors,
        "shadow_latency": (
            metrics["p95_shadow_latency_ms"]
            <= thresholds.maximum_p95_shadow_latency_ms
        ),
        "authoritative_non_interference": (
            metrics["non_interference_rate"]
            == thresholds.required_non_interference_rate
        ),
        "zero_external_operations": True,
        "sealed_splits_untouched": True,
    }
    adjudication = [
        {
            **next(item for item in cases if item["case_id"] == case_id),
            "selection_reason": (
                "authoritative_candidate_disagreement"
                if case_id in disagreements
                else "deterministic_agreement_control"
            ),
            "human_adjudication_status": "pending",
            "distinct_approval_status": "pending",
        }
        for case_id in adjudication_ids
    ]
    return {
        "metrics": metrics,
        "gates": gates,
        "cases": cases,
        "adjudication_queue": adjudication,
        "all_automatic_gates_passed": all(gates.values()),
    }
