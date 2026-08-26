"""Offline causal audit for the V5 development verdict path.

This module consumes only already-exposed development artifacts.  It never
submits jobs, calls search/model providers, changes review state, or accesses a
sealed evaluation split.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Any

_DIAGNOSTIC_EQUIVALENCE = {
    frozenset(("supported", "mostly_supported")),
    frozenset(("unsupported", "unverifiable")),
}


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def diagnostic_label_match(expected: str, observed: str) -> bool:
    """Return a non-promotional, adjacency-aware diagnostic match."""
    return expected == observed or frozenset((expected, observed)) in _DIAGNOSTIC_EQUIVALENCE


def classify_path_observation(observation: dict[str, Any]) -> tuple[str, ...]:
    """Classify non-exclusive divergence stages for one exposed case."""
    expected = str(observation.get("expected_verdict") or "")
    observed = str(observation.get("observed_verdict") or "")
    policy = str(observation.get("policy_candidate_verdict") or "")
    stages: list[str] = []
    if not observation.get("gold_origin_family_retrieved"):
        stages.append("retrieval")
    if expected == "contradicted" and not observation.get("contradictory_evidence_retrieved"):
        stages.append("challenger")
    if not observation.get("verification_state_correct"):
        stages.append("verification")
    if expected != observed:
        stages.append("model_judgment")
    if expected != policy:
        stages.append("deterministic_policy_candidate")
    if not observation.get("expected_review_required") and observation.get(
        "observed_review_required"
    ):
        stages.append("review_routing")
    if observation.get("publication_blocked") and not observation.get("expected_review_required"):
        stages.append("publication_gate")
    return tuple(stages)


def build_verdict_path_audit(
    *,
    pre_v5_baseline: dict[str, Any],
    current_run: dict[str, Any],
    quality_audit: dict[str, Any],
    v5_history: Iterable[tuple[str, dict[str, Any]]],
) -> dict[str, Any]:
    """Build an evidence-backed comparison without claiming dataset equivalence."""
    observations = list(quality_audit.get("observations") or [])
    stage_cases: dict[str, list[str]] = {}
    for observation in observations:
        for stage in classify_path_observation(observation):
            stage_cases.setdefault(stage, []).append(str(observation["case_id"]))

    case_count = len(observations)
    exact = sum(
        item.get("expected_verdict") == item.get("observed_verdict") for item in observations
    )
    adjacent = sum(
        diagnostic_label_match(
            str(item.get("expected_verdict") or ""),
            str(item.get("observed_verdict") or ""),
        )
        for item in observations
    )
    gold_hits = [item for item in observations if item.get("gold_origin_family_retrieved")]
    gold_misses = [item for item in observations if not item.get("gold_origin_family_retrieved")]
    policy_repairs = [
        str(item["case_id"])
        for item in observations
        if item.get("expected_verdict") != item.get("observed_verdict")
        and item.get("expected_verdict") == item.get("policy_candidate_verdict")
    ]
    policy_harms = [
        str(item["case_id"])
        for item in observations
        if item.get("expected_verdict") == item.get("observed_verdict")
        and item.get("expected_verdict") != item.get("policy_candidate_verdict")
    ]
    history = []
    for artifact_name, artifact in v5_history:
        summary = artifact.get("summary") or {}
        history.append(
            {
                "artifact": artifact_name,
                "status": artifact.get("status"),
                "evaluable_cases": summary.get("evaluable_case_count"),
                "verdict_exact_accuracy": summary.get("verdict_exact_accuracy"),
                "review_route_accuracy": summary.get("review_route_accuracy"),
                "mean_model_cost_usd": summary.get("mean_measured_model_cost_usd"),
            }
        )

    pre_cases = {str(item["case_id"]) for item in pre_v5_baseline.get("cases") or []}
    current_cases = {str(item["case_id"]) for item in observations}
    quality_metrics = quality_audit.get("metrics") or {}
    confusions = Counter(
        f"{item.get('expected_verdict')}->{item.get('observed_verdict')}"
        for item in observations
        if item.get("expected_verdict") != item.get("observed_verdict")
    )
    return {
        "stage": "V5.4j",
        "status": "offline_verdict_path_reconciliation_complete",
        "decision": "block_additional_paid_replay_pending_causal_remediation",
        "boundaries": {
            "provider_calls": 0,
            "search_calls": 0,
            "jobs_submitted": 0,
            "review_decisions_created": 0,
            "sealed_data_accessed": False,
        },
        "comparability": {
            "pre_v5_case_count": len(pre_cases),
            "current_case_count": len(current_cases),
            "overlapping_case_ids": sorted(pre_cases & current_cases),
            "pre_v5_reviewed_label_accuracy": pre_v5_baseline.get("verdict_accuracy"),
            "current_exact_accuracy": _ratio(exact, case_count),
            "conclusion": (
                "The 90% pre-V5 result and V5 result are not a longitudinal accuracy "
                "series: they use disjoint cases, different label granularity, and different "
                "artifact contracts. The pre-V5 score is a retained benchmark baseline, not "
                "evidence that V5 annotations are low quality."
            ),
        },
        "current_diagnostics": {
            "exact_matches": exact,
            "case_count": case_count,
            "diagnostic_adjacent_label_matches": adjacent,
            "diagnostic_adjacent_label_accuracy": _ratio(adjacent, case_count),
            "verdict_confusions": dict(confusions.most_common()),
            "gold_family_hit_cases": len(gold_hits),
            "gold_family_hit_exact_matches": sum(
                item.get("expected_verdict") == item.get("observed_verdict") for item in gold_hits
            ),
            "gold_family_miss_cases": len(gold_misses),
            "gold_family_miss_exact_matches": sum(
                item.get("expected_verdict") == item.get("observed_verdict") for item in gold_misses
            ),
            "evidence_family_recall": quality_metrics.get("evidence_family_recall"),
            "contradictory_evidence_recall": quality_metrics.get("contradictory_evidence_recall"),
            "verification_state_accuracy": quality_metrics.get("verification_state_accuracy"),
            "citation_precision": quality_metrics.get("citation_precision"),
            "material_citation_completeness": quality_metrics.get("material_citation_completeness"),
        },
        "nonexclusive_divergence_stages": {
            stage: {"count": len(case_ids), "case_ids": sorted(case_ids)}
            for stage, case_ids in sorted(stage_cases.items())
        },
        "policy_counterfactual": {
            "observed_exact": exact,
            "policy_candidate_exact": sum(
                item.get("expected_verdict") == item.get("policy_candidate_verdict")
                for item in observations
            ),
            "repairs": policy_repairs,
            "harms": policy_harms,
            "safe_to_apply_blindly": False,
        },
        "implementation_findings": [
            {
                "severity": "critical",
                "component": "retrieval_and_challenger",
                "finding": (
                    "Gold-origin-family recall is below half and no expected-contradicted "
                    "case retained contradictory evidence."
                ),
            },
            {
                "severity": "critical",
                "component": "judgment_reconciliation",
                "finding": (
                    "Finding the gold source family is insufficient: only one gold-hit case "
                    "received the exact label. Stance, proposition binding, and taxonomy "
                    "reconciliation remain defective."
                ),
            },
            {
                "severity": "critical",
                "component": "policy_application_boundary",
                "finding": (
                    "InvestigationService calculates a deterministic policy candidate but "
                    "does not apply it for ordinary non-social investigations. Blindly "
                    "applying it is also unsafe because the measured counterfactual has no "
                    "net accuracy benefit."
                ),
            },
            {
                "severity": "high",
                "component": "policy_taxonomy",
                "finding": (
                    "The deterministic resolution matrix has no mostly_supported outcome, "
                    "so it cannot faithfully reconcile the complete V5 verdict taxonomy."
                ),
            },
            {
                "severity": "high",
                "component": "compound_claim_binding",
                "finding": (
                    "The ledger currently applies one global stance-ID set to every material "
                    "proposition; it cannot independently resolve compound clauses."
                ),
            },
            {
                "severity": "high",
                "component": "verification",
                "finding": (
                    "Typed verification state agrees with approved gold in fewer than half "
                    "of current reduced-replay cases."
                ),
            },
        ],
        "remediation_order": [
            (
                "Define one proposition-scoped evidence-link contract shared by stance, "
                "ledger, verification and judgment."
            ),
            "Repair contradiction retrieval and stance classification before judgment tuning.",
            (
                "Extend deterministic reconciliation to the complete V5 taxonomy, including "
                "mostly_supported, without applying it globally yet."
            ),
            (
                "Run an offline oracle-packet ablation to isolate judgment quality from "
                "retrieval quality."
            ),
            (
                "Run an offline retrieved-packet ablation to measure stance and verification "
                "effects independently."
            ),
            (
                "Authorize another paid development replay only after both offline ablations "
                "pass frozen gates."
            ),
        ],
        "v5_history": history,
        "current_run_status": current_run.get("status"),
    }
