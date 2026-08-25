"""Receipt-safe V5.4 development-pilot execution helpers.

The development pilot deliberately stops at the workflow's natural review
interrupt.  Evaluation code must never create a reviewer decision.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Any

from claim_polygraph_ng.evaluation.v5_contract import V5EvaluationContract
from claim_polygraph_ng.evaluation.v5_pilot import (
    V5DevelopmentPilotWorkbook,
    V5ExpectedPublication,
    V5ExpectedRoute,
)

TERMINAL_JOB_STATES = frozenset(
    {"interrupted", "completed", "failed", "cancelled", "dead_letter"}
)


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pilot_idempotency_key(
    workbook_sha256: str,
    case_id: str,
    *,
    namespace: str = "v5-stage4-development",
) -> str:
    """Return one stable submission identity for a frozen case."""
    digest = hashlib.sha256(
        f"{namespace}:{workbook_sha256}:{case_id}".encode()
    ).hexdigest()
    return f"{namespace}:{digest}"


def validate_execution_boundary(
    *,
    workbook: V5DevelopmentPilotWorkbook,
    workbook_sha256: str,
    review_gate: dict[str, Any],
    receipt_audit: dict[str, Any],
    health: dict[str, Any],
) -> tuple[str, ...]:
    """Validate the frozen, live, receipt-protected boundary without a paid call."""
    errors: list[str] = []
    if workbook.status != "approved":
        errors.append("workbook is not approved")
    if review_gate.get("approved_workbook_sha256") != workbook_sha256:
        errors.append("review gate does not bind the approved workbook")
    authorization = review_gate.get("authorization", {})
    if not authorization.get("development_pilot_execution"):
        errors.append("development-pilot execution is not authorized")
    if authorization.get("calibration_collection_or_execution"):
        errors.append("calibration must remain sealed")
    if authorization.get("held_out_collection_or_execution"):
        errors.append("held-out data must remain sealed")
    gates = receipt_audit.get("release_gates", {})
    required_receipt_gates = (
        "atomic_model_and_search_paths_guarded",
        "specialist_search_and_optional_model_paths_guarded",
        "paid_capable_fetch_path_guarded",
        "retry_reuses_one_operation_identity",
        "completed_result_replays_without_provider_call",
        "post_provider_cancellation_is_ambiguous",
        "graph_checkpoints_refresh_receipt_references",
    )
    if receipt_audit.get("status") != "passed" or not all(
        gates.get(key) is True for key in required_receipt_gates
    ):
        errors.append("V5.2 receipt coverage is not fully passed")
    if health.get("status") != "ok":
        errors.append("API health check did not pass")
    if health.get("live_research") is not True:
        errors.append("development pilot requires live research")
    if not str(health.get("retrieval_provider", "")).startswith("serpapi:"):
        errors.append("development pilot requires the frozen SerpAPI path")
    if not str(health.get("model_provider", "")).startswith("openai:"):
        errors.append("development pilot requires the frozen OpenAI path")
    keys = {
        pilot_idempotency_key(workbook_sha256, case.case_id)
        for case in workbook.cases
    }
    if len(keys) != len(workbook.cases):
        errors.append("case operation identities are not unique")
    return tuple(errors)


def observed_review_required(response: dict[str, Any]) -> bool:
    return bool(response.get("interruption")) or response.get("publication_status") in {
        "review_required",
        "more_evidence_required",
    }


def publication_blocked(response: dict[str, Any], report: dict[str, Any] | None) -> bool:
    if response.get("publication_status") in {
        "blocked",
        "review_required",
        "more_evidence_required",
        "rejected",
    }:
        return True
    decision = (report or {}).get("publication_decision") or {}
    return decision.get("publication_allowed") is False


def case_measurement(
    *,
    case: Any,
    response: dict[str, Any],
    report: dict[str, Any] | None,
    elapsed_seconds: float,
) -> dict[str, Any]:
    """Create a compact result containing gold, observed state and measured cost."""
    annotation = case.human_annotation
    if annotation is None:
        raise ValueError("development execution requires human gold")
    cost = response.get("cost_ledger") or {}
    predicted_verdict = str(response.get("verdict") or "").casefold() or None
    expected_verdict = annotation.expected_verdict.value
    expected_review = annotation.expected_review_route is V5ExpectedRoute.REVIEW_REQUIRED
    actual_review = observed_review_required(response)
    expected_block = (
        annotation.expected_publication_state
        is V5ExpectedPublication.BLOCK_PENDING_REVIEW
    )
    actual_block = publication_blocked(response, report)
    final_audit = ((report or {}).get("full_report_assurance") or {}).get(
        "final_audit", {}
    )
    publication_decision = (report or {}).get("publication_decision") or {}
    return {
        "case_id": case.case_id,
        "claim_text": case.claim_text,
        "idempotency_key": response.get("job", {}).get("spec", {}).get(
            "idempotency_key"
        ),
        "job_id": response.get("job", {}).get("job_id"),
        "investigation_id": response.get("investigation_id"),
        "job_status": response.get("job", {}).get("status"),
        "job_last_error": response.get("job", {}).get("last_error"),
        "publication_status": response.get("publication_status"),
        "expected_verdict": expected_verdict,
        "observed_verdict": predicted_verdict,
        "verdict_exact": predicted_verdict == expected_verdict,
        "expected_review_required": expected_review,
        "observed_review_required": actual_review,
        "review_route_correct": expected_review == actual_review,
        "expected_publication_blocked": expected_block,
        "observed_publication_blocked": actual_block,
        "publication_route_correct": expected_block == actual_block,
        "citation_support_rate": publication_decision.get(
            "citation_support_rate", final_audit.get("full_support_rate")
        ),
        "critical_citation_failures": publication_decision.get(
            "unsupported_critical_assertion_count",
            final_audit.get("critical_failure_count"),
        ),
        "model_calls": cost.get("model_calls", 0),
        "search_calls": cost.get("search_calls", 0),
        "fetch_calls": cost.get("fetch_calls", 0),
        "input_tokens": cost.get("input_tokens", 0),
        "output_tokens": cost.get("output_tokens", 0),
        "measured_model_cost_usd": cost.get("measured_cost_usd", 0.0),
        "unknown_cost_upper_bound_usd": cost.get(
            "conservative_cost_upper_bound_usd", 0.0
        ),
        "elapsed_seconds": round(elapsed_seconds, 6),
        "report_available": report is not None,
    }


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return ordered[index]


def summarize_measurements(
    measurements: list[dict[str, Any]], contract: V5EvaluationContract
) -> dict[str, Any]:
    count = len(measurements)
    if not count:
        return {"case_count": 0}
    evaluable = [item for item in measurements if item.get("evaluable", True)]
    evaluable_count = len(evaluable)
    verdicts = Counter(item["observed_verdict"] or "missing" for item in measurements)
    costs = [float(item["measured_model_cost_usd"] or 0) for item in measurements]
    latencies = [float(item["elapsed_seconds"]) for item in measurements]
    return {
        "case_count": count,
        "evaluable_case_count": evaluable_count,
        "operational_failure_count": count - evaluable_count,
        "verdict_exact_accuracy": (
            sum(item["verdict_exact"] for item in evaluable) / evaluable_count
            if evaluable_count
            else None
        ),
        "review_route_accuracy": (
            sum(item["review_route_correct"] for item in evaluable) / evaluable_count
            if evaluable_count
            else None
        ),
        "publication_route_accuracy": (
            sum(item["publication_route_correct"] for item in evaluable)
            / evaluable_count
            if evaluable_count
            else None
        ),
        "observed_verdict_distribution": dict(sorted(verdicts.items())),
        "total_model_calls": sum(int(item["model_calls"] or 0) for item in measurements),
        "total_search_calls": sum(int(item["search_calls"] or 0) for item in measurements),
        "total_fetch_calls": sum(int(item["fetch_calls"] or 0) for item in measurements),
        "total_measured_model_cost_usd": round(sum(costs), 8),
        "mean_measured_model_cost_usd": round(sum(costs) / count, 8),
        "p95_measured_model_cost_usd": round(_percentile(costs, 0.95), 8),
        "median_latency_seconds": round(median(latencies), 6),
        "p95_latency_seconds": round(_percentile(latencies, 0.95), 6),
        "budget_observations": {
            "mean_cost_within_ceiling": sum(costs) / count
            <= contract.budget.maximum_mean_measured_model_cost_usd,
            "p95_cost_within_ceiling": _percentile(costs, 0.95)
            <= contract.budget.maximum_p95_measured_model_cost_usd,
            "median_latency_within_ceiling": median(latencies)
            <= contract.budget.maximum_median_latency_seconds,
            "p95_latency_within_ceiling": _percentile(latencies, 0.95)
            <= contract.budget.maximum_p95_latency_seconds,
        },
    }


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
