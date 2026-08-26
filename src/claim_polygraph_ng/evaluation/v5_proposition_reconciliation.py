"""Offline V5.4k proposition-scoped reconciliation ablations."""

from __future__ import annotations

from collections import Counter
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from claim_polygraph_ng.analysis.argument_ledger import build_argument_ledger
from claim_polygraph_ng.analysis.judgment_policy import (
    allowed_labels_for_resolution,
    enforce_judgment_policy,
)
from claim_polygraph_ng.domain import (
    ArgumentLedger,
    AtomicClaim,
    Evidence,
    InvestigationProvenance,
    MaterialProposition,
    PropositionResolution,
    Verdict,
    VerdictLabel,
    VerificationPacketV2,
)

_ORACLE_RESOLUTION = {
    VerdictLabel.SUPPORTED: PropositionResolution.SUPPORTED,
    VerdictLabel.MOSTLY_SUPPORTED: PropositionResolution.QUALIFIED,
    VerdictLabel.MIXED: PropositionResolution.QUALIFIED,
    VerdictLabel.MISLEADING: PropositionResolution.QUALIFIED,
    VerdictLabel.OUTDATED: PropositionResolution.CONTRADICTED,
    VerdictLabel.UNSUPPORTED: PropositionResolution.UNRESOLVED,
    VerdictLabel.CONTRADICTED: PropositionResolution.CONTRADICTED,
    VerdictLabel.UNVERIFIABLE: PropositionResolution.UNRESOLVED,
}


def oracle_resolution(label: VerdictLabel) -> PropositionResolution:
    """Map reviewed V5 labels to their necessary ledger resolution class."""
    return _ORACLE_RESOLUTION[label]


def build_stage4k_ablation(
    *,
    workbook: dict[str, Any],
    quality_audit: dict[str, Any],
    reports: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compare legacy, scoped retrieved-packet and gold-oracle boundaries."""
    cases_by_id = {item["case_id"]: item for item in workbook["cases"]}
    observations = list(quality_audit.get("observations") or ())
    results = []
    for observation in observations:
        case_id = str(observation["case_id"])
        case = cases_by_id[case_id]
        report = reports[case_id]
        expected = VerdictLabel(case["human_annotation"]["expected_verdict"])
        oracle = oracle_resolution(expected)
        oracle_allowed = allowed_labels_for_resolution(oracle)

        claim = AtomicClaim.model_validate(report["claim"])
        propositions = tuple(
            MaterialProposition(
                proposition_id=uuid5(NAMESPACE_URL, f"v5.4k/{claim.claim_id}/{index}/{text}"),
                claim_id=claim.claim_id,
                text=text,
            )
            for index, text in enumerate(case["human_annotation"]["material_assertions"], start=1)
        )
        scoped_ledger = build_argument_ledger(
            claim=claim,
            evidence=tuple(Evidence.model_validate(item) for item in report["evidence"]),
            verification=VerificationPacketV2.model_validate(report["verification_packet"]),
            provenance=(
                InvestigationProvenance.model_validate(report["provenance"])
                if report.get("provenance")
                else None
            ),
            propositions=propositions,
        )
        verdict = Verdict.model_validate(report["verdict"])
        scoped_candidate, _ = enforce_judgment_policy(verdict, scoped_ledger)
        historical_ledger = ArgumentLedger.model_validate(report["argument_ledger"])
        historical_candidate, _ = enforce_judgment_policy(verdict, historical_ledger)
        assigned_evidence = [
            evidence_id
            for binding in scoped_ledger.proposition_scope_bindings
            for evidence_id in binding.evidence_ids
        ]
        results.append(
            {
                "case_id": case_id,
                "expected": expected.value,
                "observed": verdict.label.value,
                "historical_complete_matrix_candidate": historical_candidate.label.value,
                "scoped_retrieved_packet_candidate": scoped_candidate.label.value,
                "oracle_resolution": oracle.value,
                "oracle_allowed_labels": [item.value for item in oracle_allowed],
                "oracle_taxonomy_representable": expected in oracle_allowed,
                "material_propositions": len(propositions),
                "scoped_bindings": len(scoped_ledger.proposition_scope_bindings),
                "unambiguously_assigned_evidence": len(assigned_evidence),
                "duplicate_scoped_evidence_links": len(assigned_evidence)
                - len(set(assigned_evidence)),
                "verification_gold_matches_retrieved": bool(
                    observation.get("verification_state_correct")
                ),
                "gold_family_retrieved": bool(observation.get("gold_origin_family_retrieved")),
            }
        )

    count = len(results)
    observed_exact = sum(item["expected"] == item["observed"] for item in results)
    historical_exact = sum(
        item["expected"] == item["historical_complete_matrix_candidate"] for item in results
    )
    scoped_exact = sum(
        item["expected"] == item["scoped_retrieved_packet_candidate"] for item in results
    )
    oracle_coverage = sum(item["oracle_taxonomy_representable"] for item in results)
    duplicate_links = sum(item["duplicate_scoped_evidence_links"] for item in results)
    confusions = Counter(
        f"{item['expected']}->{item['scoped_retrieved_packet_candidate']}"
        for item in results
        if item["expected"] != item["scoped_retrieved_packet_candidate"]
    )
    gates = {
        "oracle_taxonomy_coverage_100pct": oracle_coverage == count,
        "scoped_bindings_complete": all(
            item["scoped_bindings"] == item["material_propositions"] for item in results
        ),
        "no_duplicate_scoped_evidence_links": duplicate_links == 0,
        "retrieved_packet_non_regression": scoped_exact >= observed_exact,
        "retrieved_packet_exact_at_least_60pct": (scoped_exact / count) >= 0.60,
    }
    return {
        "stage": "V5.4k",
        "status": "offline_ablations_complete",
        "decision": (
            "offline_gates_passed_paid_replay_may_be_considered"
            if all(gates.values())
            else "block_paid_replay_continue_offline_remediation"
        ),
        "boundaries": {
            "provider_calls": 0,
            "search_calls": 0,
            "model_calls": 0,
            "jobs_submitted": 0,
            "review_decisions_created": 0,
            "persisted_reports_mutated": 0,
            "sealed_data_accessed": False,
        },
        "frozen_gates": gates,
        "metrics": {
            "case_count": count,
            "observed_exact": observed_exact,
            "historical_complete_matrix_exact": historical_exact,
            "scoped_retrieved_packet_exact": scoped_exact,
            "oracle_taxonomy_coverage": oracle_coverage / count,
            "verification_gold_match_count": sum(
                item["verification_gold_matches_retrieved"] for item in results
            ),
            "gold_family_retrieved_count": sum(item["gold_family_retrieved"] for item in results),
            "duplicate_scoped_evidence_links": duplicate_links,
            "scoped_candidate_confusions": dict(confusions.most_common()),
        },
        "interpretation": {
            "oracle_packet": (
                "Tests whether the deterministic resolution contract can represent every "
                "reviewed V5 label. It is a contract upper bound, not an accuracy score."
            ),
            "retrieved_packet": (
                "Rebuilds proposition-scoped ledgers from already persisted evidence and "
                "verification artifacts. It isolates reconciliation from new retrieval."
            ),
            "promotion_boundary": (
                "The complete matrix remains counterfactual and is not globally applied."
            ),
        },
        "cases": results,
    }
