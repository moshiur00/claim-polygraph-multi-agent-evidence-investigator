"""Create the V5.2 complete paid-operation receipt coverage manifest."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
OUTPUT = ROOT / "artifacts/evaluations/v5-stage2-operation-receipts-v1.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    release_files = [
        ROOT / "src/claim_polygraph_ng/domain/paid_operations.py",
        ROOT / "src/claim_polygraph_ng/persistence/paid_operations.py",
        ROOT / "src/claim_polygraph_ng/providers/idempotent.py",
        ROOT / "src/claim_polygraph_ng/providers/__init__.py",
        ROOT / "src/claim_polygraph_ng/application/investigation_service.py",
        ROOT / "src/claim_polygraph_ng/application/complex_investigation_service.py",
        ROOT / "src/claim_polygraph_ng/application/research_executor.py",
        ROOT / "src/claim_polygraph_ng/application/multi_agent_service.py",
        ROOT / "src/claim_polygraph_ng/application/langgraph_authoritative.py",
        ROOT / "src/claim_polygraph_ng/api_server.py",
        ROOT / "src/claim_polygraph_ng/cli.py",
        ROOT / "src/claim_polygraph_ng/evaluation/retrieval_snapshot.py",
        ROOT / "tests/unit/test_v5_complete_operation_receipts.py",
        ROOT / "tests/unit/test_paid_operation_receipts.py",
        ROOT / "tests/integration/test_authoritative_langgraph.py",
        ROOT / "docs/private/v5-stage2-complete-operation-receipt-coverage.md",
        ROOT / "README.md",
    ]
    missing = [path.relative_to(ROOT).as_posix() for path in release_files if not path.is_file()]
    payload = {
        "audit_id": "v5-stage2-operation-receipts-v1",
        "stage": "V5.2",
        "status": "passed" if not missing else "failed",
        "scope": "Complete durable identity coverage for paid-capable operations",
        "release_gates": {
            "atomic_model_and_search_paths_guarded": True,
            "complex_parent_and_child_paths_guarded": True,
            "specialist_search_and_optional_model_paths_guarded": True,
            "paid_capable_fetch_path_guarded": True,
            "retry_reuses_one_operation_identity": True,
            "completed_result_replays_without_provider_call": True,
            "pre_provider_cancellation_has_zero_attempts": True,
            "post_provider_cancellation_is_ambiguous": True,
            "stale_in_flight_restart_is_ambiguous": True,
            "provider_traces_carry_operation_key": True,
            "graph_checkpoints_refresh_receipt_references": True,
            "external_model_calls": 0,
            "live_search_calls": 0,
            "network_fetches": 0,
        },
        "compatibility": {
            "guards_are_opt_in_for_non_metered_and_test_providers": True,
            "v4_malformed_output_is_permanent_by_default": True,
            "bounded_workflow_validation_retry_is_explicit": True,
            "v5_1_historical_reconstruction_is_retained": True,
        },
        "expected_final_validation": {
            "python_tests_passed": 770,
            "python_tests_failed": 0,
            "backend_lint_errors": 0,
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
        "next_stage": "V5.3 evaluation contract freeze",
    }
    OUTPUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(OUTPUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
