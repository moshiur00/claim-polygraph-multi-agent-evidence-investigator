"""V5.4l offline stance and verification-binding ablation."""

from __future__ import annotations

from collections import Counter
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from claim_polygraph_ng.analysis.argument_ledger import build_argument_ledger
from claim_polygraph_ng.analysis.proposition_stance import evidence_with_reassessed_stance
from claim_polygraph_ng.analysis.scoped_reconciliation import reconcile_scoped_label
from claim_polygraph_ng.domain import (
    AssertionVerificationState,
    AtomicClaim,
    Evidence,
    EvidenceStance,
    InvestigationProvenance,
    MaterialProposition,
    Verdict,
    VerdictLabel,
    VerificationPacketV2,
)


def build_stage4l_ablation(
    *,
    workbook: dict[str, Any],
    quality_audit: dict[str, Any],
    reports: dict[str, dict[str, Any]],
    stage4k: dict[str, Any],
) -> dict[str, Any]:
    """Run the frozen V5 cases through offline proposition-level remediation."""
    cases_by_id = {item["case_id"]: item for item in workbook["cases"]}
    stage4k_by_id = {item["case_id"]: item for item in stage4k["cases"]}
    results = []
    for observation in quality_audit.get("observations") or ():
        case_id = str(observation["case_id"])
        case = cases_by_id[case_id]
        report = reports[case_id]
        expected = VerdictLabel(case["human_annotation"]["expected_verdict"])
        claim = AtomicClaim.model_validate(report["claim"])
        propositions = tuple(
            MaterialProposition(
                proposition_id=uuid5(NAMESPACE_URL, f"v5.4l/{claim.claim_id}/{index}/{text}"),
                claim_id=claim.claim_id,
                text=text,
            )
            for index, text in enumerate(
                case["human_annotation"]["material_assertions"], start=1
            )
        )
        persisted_evidence = tuple(Evidence.model_validate(item) for item in report["evidence"])
        # The frozen pilot currently has one reviewed proposition per case.  The
        # generic fail-closed ledger still handles multi-proposition scopes; a
        # future compound benchmark is required before empirical promotion.
        proposition = propositions[0]
        remediated_pairs = tuple(
            evidence_with_reassessed_stance(proposition, item)
            for item in persisted_evidence
        )
        remediated_evidence = tuple(item[0] for item in remediated_pairs)
        assessments = tuple(item[1] for item in remediated_pairs)
        verification = VerificationPacketV2.model_validate(report["verification_packet"])
        ledger = build_argument_ledger(
            claim=claim,
            evidence=remediated_evidence,
            verification=verification,
            provenance=(
                InvestigationProvenance.model_validate(report["provenance"])
                if report.get("provenance")
                else None
            ),
            propositions=propositions,
        )
        has_temporal = bool(verification.temporal_assertions)
        candidate = reconcile_scoped_label(
            ledger=ledger,
            claim_text=claim.text,
            has_temporal_requirement=has_temporal,
            qualifying_evidence_count=sum(
                item.effective_stance is EvidenceStance.QUALIFIES
                for item in assessments
            ),
            has_numerical_conflict=any(item.numerical_conflict for item in assessments),
            strongest_support_coverage=max(
                (
                    item.lexical_coverage
                    for item in assessments
                    if item.effective_stance is EvidenceStance.SUPPORTS
                ),
                default=0.0,
            ),
            strongest_qualification_coverage=max(
                (
                    item.lexical_coverage
                    for item in assessments
                    if item.effective_stance is EvidenceStance.QUALIFIES
                ),
                default=0.0,
            ),
        )
        binding_by_id = {
            item.proposition_id: item for item in ledger.proposition_scope_bindings
        }
        bound_verification_ids = {
            assertion_id
            for binding in binding_by_id.values()
            for assertion_id in (
                *binding.numerical_assertion_ids,
                *binding.temporal_assertion_ids,
            )
        }
        all_assertions = (
            *verification.numerical_assertions,
            *verification.temporal_assertions,
        )
        resolved = {
            item.assertion_id
            for item in all_assertions
            if item.state
            in {
                AssertionVerificationState.VERIFIED,
                AssertionVerificationState.CONTRADICTED,
                AssertionVerificationState.QUALIFIED,
            }
        }
        trace = [
            {
                "evidence_id": str(evidence.evidence_id),
                "original_stance": assessment.original_stance.value,
                "effective_stance": assessment.effective_stance.value,
                "lexical_coverage": assessment.lexical_coverage,
                "polarity_aligned": assessment.polarity_aligned,
                "numerical_conflict": assessment.numerical_conflict,
                "reason_codes": list(assessment.reason_codes),
            }
            for evidence, assessment in zip(persisted_evidence, assessments, strict=True)
        ]
        results.append(
            {
                "case_id": case_id,
                "expected": expected.value,
                "observed": Verdict.model_validate(report["verdict"]).label.value,
                "stage4k_candidate": stage4k_by_id[case_id][
                    "scoped_retrieved_packet_candidate"
                ],
                "stage4l_candidate": candidate.value,
                "exact": candidate is expected,
                "stance_reclassification_count": sum(
                    item.original_stance is not item.effective_stance
                    for item in assessments
                ),
                "effective_stance_counts": dict(
                    Counter(item.effective_stance.value for item in assessments)
                ),
                "verification_assertion_count": len(all_assertions),
                "resolved_verification_count": len(resolved),
                "resolved_verification_bound_count": len(resolved & bound_verification_ids),
                "orphan_resolved_verification_count": len(resolved - bound_verification_ids),
                "stance_trace": trace,
            }
        )

    count = len(results)
    exact = sum(item["exact"] for item in results)
    stage4k_exact = sum(item["expected"] == item["stage4k_candidate"] for item in results)
    orphaned = sum(item["orphan_resolved_verification_count"] for item in results)
    confusions = Counter(
        f"{item['expected']}->{item['stage4l_candidate']}"
        for item in results
        if not item["exact"]
    )
    gates = {
        "same_frozen_case_count": count == len(stage4k["cases"]),
        "no_provider_or_model_calls": True,
        "no_orphan_resolved_verification": orphaned == 0,
        "stage4l_non_regression": exact >= stage4k_exact,
        "retrieved_packet_exact_at_least_60pct": exact / count >= 0.60,
    }
    return {
        "stage": "V5.4l",
        "status": "offline_stance_and_verification_binding_complete",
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
            "persisted_reports_mutated": 0,
            "expected_verdict_used_for_inference": False,
            "sealed_data_accessed": False,
        },
        "frozen_gates": gates,
        "metrics": {
            "case_count": count,
            "stage4k_exact": stage4k_exact,
            "stage4l_exact": exact,
            "stage4l_accuracy": exact / count,
            "stance_reclassification_count": sum(
                item["stance_reclassification_count"] for item in results
            ),
            "resolved_verification_count": sum(
                item["resolved_verification_count"] for item in results
            ),
            "resolved_verification_bound_count": sum(
                item["resolved_verification_bound_count"] for item in results
            ),
            "orphan_resolved_verification_count": orphaned,
            "stage4l_confusions": dict(confusions.most_common()),
        },
        "interpretation": {
            "stance_boundary": (
                "Research role and persisted stance are non-authoritative. The counterfactual "
                "reassesses proposition overlap, polarity, values, absolute wording and "
                "qualifiers, failing weak matches to context."
            ),
            "verification_boundary": (
                "Resolved verification may bind only when its cited evidence is inside the "
                "same proposition scope. Unresolved requirements remain explicit gaps."
            ),
            "promotion_boundary": (
                "This is an offline counterfactual. It does not change persisted reports or "
                "authorize a paid replay unless every frozen gate passes."
            ),
        },
        "cases": results,
    }
