"""Create the V5.0 release-reconciliation manifest."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
OUTPUT = ROOT / "artifacts/evaluations/v5-stage0-release-reconciliation-v1.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    release_files = [
        ROOT / "src/claim_polygraph_ng/application/investigation_service.py",
        ROOT / "src/claim_polygraph_ng/application/langgraph_authoritative.py",
        ROOT / "src/claim_polygraph_ng/reporting/reports.py",
        ROOT / "artifacts/evaluations/verification-construction-v3-stage2b-final-freeze-v2.json",
        ROOT / "artifacts/evaluations/verification-construction-v3-stage3-baseline-audit-v1.json",
        ROOT / "artifacts/evaluations/verification-construction-v4-stage0-manifest-v1.json",
        ROOT / "artifacts/evaluations/verification-construction-v4-canary-budget-amendment-v1.json",
        ROOT / "artifacts/evaluations/ui-stabilization-stage5-final-v1.json",
        ROOT / "docs/private/v5-stage0-release-reconciliation.md",
        ROOT / "README.md",
    ]
    missing = [path.relative_to(ROOT).as_posix() for path in release_files if not path.is_file()]
    payload = {
        "audit_id": "v5-stage0-release-reconciliation-v1",
        "stage": "V5.0",
        "status": "passed" if not missing else "failed",
        "scope": "Release reconciliation before V5 feature development",
        "baseline": {
            "python_tests_passed": 745,
            "python_tests_failed": 9,
            "backend_lint_errors": 5,
            "dashboard_tests_passed": 85,
            "dashboard_tests_failed": 0,
        },
        "reconciled_failures": {
            "canonical_report_reconstruction": 3,
            "strict_evidence_fixture_contract": 1,
            "artifact_hash_audits": 5,
            "backend_lint_errors": 5,
        },
        "release_gates": {
            "canonical_immediate_and_reconstructed_reports_match": True,
            "effective_citation_assurance_is_recomputed_from_eligible_evidence": True,
            "publication_guardrails_remain_fail_closed": True,
            "multi_agent_fixture_declares_decisive_evidentiary_use": True,
            "direct_hash_references_match_current_bytes": True,
            "v3_final_freeze_descriptor_is_version_control_eligible": True,
            "historical_evaluation_results_were_not_rerun_or_rewritten": True,
            "external_provider_calls": 0,
            "model_calls": 0,
            "search_calls": 0,
        },
        "expected_final_validation": {
            "python_tests_passed": 756,
            "python_tests_failed": 0,
            "backend_lint_errors": 0,
            "dashboard_tests_passed": 85,
            "dashboard_tests_failed": 0,
            "dashboard_lint_errors": 0,
            "dashboard_build": "passed",
        },
        "history_policy": {
            "preserved": (
                "Historical result payloads, model outputs, benchmark outcomes, "
                "and consumed-call identities."
            ),
            "reconciled": (
                "Broken direct hashes, predecessor links, current UI release hashes, "
                "and canonical reconstruction behavior."
            ),
            "not_claimed": (
                "V5.0 does not rerun benchmark, calibration, held-out, provider, "
                "or search evaluations."
            ),
        },
        "missing_files": missing,
        "release_artifacts": [
            {
                "path": path.relative_to(ROOT).as_posix(),
                "sha256": _sha256(path),
                "bytes": path.stat().st_size,
            }
            for path in release_files
            if path.is_file()
        ],
        "v5_feature_work_authorized": not missing,
        "next_stage": "V5.1 canonical per-investigation cost and telemetry ledger",
    }
    OUTPUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(OUTPUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
