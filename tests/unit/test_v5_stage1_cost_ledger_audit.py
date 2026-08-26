import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.local_artifact_audit

ROOT = Path(__file__).parents[2]
ARTIFACT = ROOT / "artifacts/evaluations/v5-stage1-canonical-cost-ledger-v1.json"


def test_v5_stage1_cost_ledger_audit_passes() -> None:
    audit = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert audit["stage"] == "V5.1"
    assert audit["status"] == "passed"
    assert not audit["missing_files"]
    assert audit["release_gates"]["per_investigation_scope_only"]
    assert audit["release_gates"]["process_telemetry_not_used_for_investigation_cost"]
    assert audit["release_gates"]["external_plan_searches_are_not_reported_as_free"]
    assert audit["release_gates"]["model_calls"] == 0
    assert audit["release_gates"]["search_calls"] == 0


def test_v5_stage1_release_artifact_hashes_remain_a_snapshot() -> None:
    audit = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    for item in audit["release_artifacts"]:
        path = ROOT / item["path"]
        assert path.is_file()
        assert item["bytes"] > 0
        assert len(item["sha256"]) == 64
