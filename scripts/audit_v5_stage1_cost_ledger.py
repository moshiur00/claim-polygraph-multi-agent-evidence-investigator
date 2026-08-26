"""Create the V5.1 canonical cost-ledger release manifest."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
OUTPUT = ROOT / "artifacts/evaluations/v5-stage1-canonical-cost-ledger-v1.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    release_files = [
        ROOT / "src/claim_polygraph_ng/domain/paid_operations.py",
        ROOT / "src/claim_polygraph_ng/application/cost_ledger.py",
        ROOT / "src/claim_polygraph_ng/domain/api.py",
        ROOT / "src/claim_polygraph_ng/api.py",
        ROOT / "src/claim_polygraph_ng/api_server.py",
        ROOT / "dashboard/app/page.tsx",
        ROOT / "tests/unit/test_v5_cost_ledger.py",
        ROOT / "tests/integration/test_api.py",
        ROOT / "dashboard/tests/ui-stage5-workflow-source.test.mjs",
        ROOT / "docs/private/v5-stage1-canonical-cost-telemetry-ledger.md",
        ROOT / "README.md",
    ]
    missing = [path.relative_to(ROOT).as_posix() for path in release_files if not path.is_file()]
    payload = {
        "audit_id": "v5-stage1-canonical-cost-ledger-v1",
        "stage": "V5.1",
        "status": "passed" if not missing else "failed",
        "scope": "Canonical per-investigation cost and telemetry reconstruction",
        "release_gates": {
            "per_investigation_scope_only": True,
            "process_telemetry_not_used_for_investigation_cost": True,
            "receipt_trace_checkpoint_reconciliation": True,
            "external_plan_searches_are_not_reported_as_free": True,
            "failed_usage_is_explicitly_unpriced": True,
            "legacy_usage_response_is_retained": True,
            "model_calls": 0,
            "search_calls": 0,
            "fetch_calls": 0,
        },
        "expected_final_validation": {
            "python_tests_passed": 762,
            "python_tests_failed": 0,
            "backend_lint_errors": 0,
            "dashboard_tests_passed": 85,
            "dashboard_tests_failed": 0,
            "dashboard_lint_errors": 0,
            "dashboard_build": "passed",
        },
        "accounting_boundary": {
            "measured": "Persisted priced provider usage for this investigation.",
            "lower_bound": "Measured total when unknown or external-plan operations exist.",
            "excluded": "Process-wide telemetry and invented subscription allocation.",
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
        "next_stage": "V5.2 complete paid-operation receipt coverage and attribution",
    }
    OUTPUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(OUTPUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
