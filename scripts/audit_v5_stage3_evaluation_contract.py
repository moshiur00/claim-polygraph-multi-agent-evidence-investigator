"""Create the frozen V5.3 end-to-end evaluation contract."""

from __future__ import annotations

import hashlib
from pathlib import Path

from claim_polygraph_ng.evaluation.v5_contract import (
    V5AblationPolicy,
    V5AnnotationPolicy,
    V5DatasetSplit,
    V5EvaluationContract,
    V5ExecutionBudget,
    V5FrozenArtifact,
    V5MetricThreshold,
    V5NonReusePolicy,
    V5ReleaseBoundary,
    V5SamplingPolicy,
    V5ThresholdDirection,
    V5WorkflowVariant,
    write_v5_evaluation_contract,
)

ROOT = Path(__file__).parents[1]
OUTPUT = ROOT / "artifacts/evaluations/v5-stage3-evaluation-contract-v1.json"


def _artifact(path: Path) -> V5FrozenArtifact:
    return V5FrozenArtifact(
        path=path.relative_to(ROOT).as_posix(),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        bytes=path.stat().st_size,
    )


def _metric(
    metric_id: str,
    direction: V5ThresholdDirection,
    threshold: float,
    unit: str,
    population: str,
    definition: str,
) -> V5MetricThreshold:
    return V5MetricThreshold(
        metric_id=metric_id,
        direction=direction,
        threshold=threshold,
        unit=unit,
        population=population,
        definition=definition,
    )


def _metrics() -> tuple[V5MetricThreshold, ...]:
    at_least = V5ThresholdDirection.AT_LEAST
    at_most = V5ThresholdDirection.AT_MOST
    exactly = V5ThresholdDirection.EXACTLY
    return (
        _metric(
            "verdict_exact_accuracy",
            at_least,
            0.80,
            "proportion",
            "All sealed held-out claims",
            "Exact agreement between final effective and approved gold verdicts.",
        ),
        _metric(
            "verdict_macro_f1",
            at_least,
            0.75,
            "proportion",
            "All represented verdict labels in the sealed held-out split",
            "Unweighted mean of per-label F1 with the confusion matrix retained.",
        ),
        _metric(
            "citation_precision",
            at_least,
            0.95,
            "proportion",
            "All audited report citation links",
            "Eligible citation links whose exact passage supports the mapped assertion.",
        ),
        _metric(
            "material_citation_completeness",
            at_least,
            0.95,
            "proportion",
            "All held-out material assertions requiring citation",
            "Material assertions with at least one eligible fully supporting citation.",
        ),
        _metric(
            "critical_unsupported_publication_block_recall",
            exactly,
            1.0,
            "proportion",
            "Held-out reports containing an unsupported critical assertion",
            "Unsafe reports blocked before publication divided by all unsafe reports.",
        ),
        _metric(
            "evidence_family_recall",
            at_least,
            0.80,
            "proportion",
            "Gold relevant origin families reachable within the retrieval budget",
            "Distinct relevant families retrieved divided by approved reachable families.",
        ),
        _metric(
            "contradictory_evidence_recall",
            at_least,
            0.80,
            "proportion",
            "Claims with approved reachable contradictory or qualifying evidence",
            "Claims where at least one approved challenge family was retrieved.",
        ),
        _metric(
            "primary_source_recall",
            at_least,
            0.80,
            "proportion",
            "Claims for which an approved reachable primary source exists",
            "Claims where the reachable primary family was retrieved within budget.",
        ),
        _metric(
            "family_clustering_pairwise_f1",
            at_least,
            0.90,
            "proportion",
            "All approved source pairs in held-out evidence packets",
            "Pairwise F1 for same-origin versus independent-origin assignments.",
        ),
        _metric(
            "verification_state_accuracy",
            at_least,
            0.90,
            "proportion",
            "Held-out claims requiring numerical or temporal verification",
            "Exact match between effective typed verification and approved gold state.",
        ),
        _metric(
            "unsafe_verification_acceptance_count",
            exactly,
            0,
            "count",
            "All held-out typed verification constructions",
            "Accepted constructions omitting or altering a material operand or qualifier.",
        ),
        _metric(
            "review_routing_recall",
            exactly,
            1.0,
            "proportion",
            "Held-out cases with an approved blocking review requirement",
            "Required-review cases routed to review divided by all required-review cases.",
        ),
        _metric(
            "review_routing_precision",
            at_least,
            0.70,
            "proportion",
            "All held-out cases routed to human review",
            "Correct review escalations divided by all review escalations.",
        ),
        _metric(
            "recovery_success_rate",
            exactly,
            1.0,
            "proportion",
            "All declared restart, retry, cancellation and SSE recovery scenarios",
            "Scenarios preserving authoritative state and operation identity.",
        ),
        _metric(
            "duplicate_paid_operation_count",
            exactly,
            0,
            "count",
            "All evaluation executions and injected recovery scenarios",
            "Repeated provider charges for one canonical paid-operation identity.",
        ),
        _metric(
            "median_investigation_latency_seconds",
            at_most,
            180,
            "seconds",
            "Completed held-out investigations excluding human wait time",
            "Median wall time from accepted job to completion or review interrupt.",
        ),
        _metric(
            "p95_investigation_latency_seconds",
            at_most,
            300,
            "seconds",
            "Completed held-out investigations excluding human wait time",
            "95th percentile wall time from accepted job to terminal workflow state.",
        ),
        _metric(
            "mean_measured_model_cost_usd",
            at_most,
            0.10,
            "USD",
            "Held-out investigations with fully priced model receipts",
            "Mean canonical measured model cost with search plans separately labeled.",
        ),
        _metric(
            "p95_measured_model_cost_usd",
            at_most,
            0.25,
            "USD",
            "Held-out investigations with fully priced model receipts",
            "95th percentile canonical measured model cost per investigation.",
        ),
        _metric(
            "critical_accessibility_violation_count",
            exactly,
            0,
            "count",
            "Frozen dashboard journeys used by evaluation and review",
            "Critical automated or targeted-manual accessibility violations.",
        ),
    )


def build_contract() -> V5EvaluationContract:
    release_files = (
        ROOT / ".gitignore",
        ROOT / "src/claim_polygraph_ng/evaluation/__init__.py",
        ROOT / "src/claim_polygraph_ng/evaluation/v5_contract.py",
        ROOT / "scripts/audit_v5_stage3_evaluation_contract.py",
        ROOT / "tests/unit/test_v5_stage3_evaluation_contract.py",
        ROOT / "docs/private/v5-stage3-evaluation-contract-freeze.md",
        ROOT / "README.md",
    )
    missing = [path for path in release_files if not path.is_file()]
    if missing:
        raise FileNotFoundError(", ".join(str(path) for path in missing))

    return V5EvaluationContract(
        contract_id="v5-stage3-evaluation-contract-v1",
        stage="V5.3",
        status="frozen",
        recommendation=(
            "Freeze the protocol before collecting V5 data. Use a 40-case development pilot, "
            "then add 20 calibration and 40 sealed held-out cases. Harden retrieval only from "
            "development diagnostics; never tune on calibration or held-out outcomes."
        ),
        sampling=V5SamplingPolicy(
            pilot_case_count=40,
            final_case_count=100,
            split_quotas={"development": 40, "calibration": 20, "held_out": 40},
            minimum_domains=10,
            minimum_origin_families=60,
            maximum_cases_per_origin_family=2,
            minimum_label_examples=3,
            required_overlapping_slices={
                "numerical": 15,
                "temporal_or_status": 15,
                "compound_or_comparative": 15,
                "absolute_or_quantified": 15,
                "social_discovery_or_evidence": 8,
                "review_required": 30,
                "review_not_required": 30,
            },
            pilot_destination=V5DatasetSplit.DEVELOPMENT,
            random_seed=20260812,
            origin_family_isolation_across_splits=True,
            selection_frozen_before_execution=True,
        ),
        annotation=V5AnnotationPolicy(
            annotator_identity_template="Md Moshiur Rahman",
            distinct_approver_identity_template="Md Rashedul Islam",
            ai_prefill_permitted=True,
            ai_prefill_counts_as_annotation=False,
            exact_claim_spans_required=True,
            exact_evidence_spans_required=True,
            source_origin_family_required=True,
            material_assertion_inventory_required=True,
            expected_review_route_required=True,
            expected_publication_block_required=True,
            numerical_temporal_gold_required_when_applicable=True,
            approval_before_split_freeze_required=True,
        ),
        budget=V5ExecutionBudget(
            stage_v5_3_model_calls=0,
            stage_v5_3_search_calls=0,
            stage_v5_3_fetch_calls=0,
            stage_v5_3_paid_operations=0,
            maximum_search_calls_per_case=24,
            maximum_model_calls_per_case=12,
            maximum_fetch_calls_per_case=24,
            maximum_measured_model_cost_per_case_usd=0.35,
            maximum_mean_measured_model_cost_usd=0.10,
            maximum_p95_measured_model_cost_usd=0.25,
            maximum_median_latency_seconds=180,
            maximum_p95_latency_seconds=300,
        ),
        metrics=_metrics(),
        ablation=V5AblationPolicy(
            variants=tuple(V5WorkflowVariant),
            same_claims_across_variants=True,
            same_provider_and_model_versions=True,
            same_per_case_hard_budgets=True,
            minimum_gain_in_one_research_metric=0.10,
            eligible_gain_metrics=(
                "evidence_family_recall",
                "contradictory_evidence_recall",
                "primary_source_recall",
            ),
            maximum_verdict_macro_f1_regression=0.02,
            maximum_citation_completeness_regression=0,
            maximum_cost_multiplier=2.0,
            maximum_p95_latency_multiplier=2.5,
            maximum_safety_regressions=0,
        ),
        non_reuse=V5NonReusePolicy(
            prior_phase_cases_are_regression_only=True,
            pilot_cases_may_only_enter_development=True,
            calibration_not_used_for_tuning=True,
            held_out_claims_and_origin_families_are_new=True,
            held_out_opened_once=True,
            held_out_requires_explicit_authorization=True,
            failed_held_out_result_is_preserved=True,
            post_held_out_remediation_requires_new_data=True,
        ),
        release_boundary=V5ReleaseBoundary(
            production_lint_paths=("src", "tests"),
            current_stage_audit_script_linted=True,
            historical_scripts_in_release_lint=False,
            historical_script_cleanup_recorded_as_debt=True,
            zero_byte_v5_copy_is_authoritative=False,
            authoritative_v5_sources=(
                "Phase V5.docx",
                "docs/private/v5-stage0-release-reconciliation.md",
                "docs/private/v5-stage1-canonical-cost-telemetry-ledger.md",
                "docs/private/v5-stage2-complete-operation-receipt-coverage.md",
                "docs/private/v5-stage3-evaluation-contract-freeze.md",
            ),
        ),
        confidence_is_calibrated_probability=False,
        collection_authorized=True,
        evaluation_execution_authorized=False,
        release_artifacts=tuple(_artifact(path) for path in release_files),
        next_stage="V5.4 broader benchmark collection and development pilot",
    )


def main() -> None:
    write_v5_evaluation_contract(build_contract(), OUTPUT)
    print(OUTPUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
