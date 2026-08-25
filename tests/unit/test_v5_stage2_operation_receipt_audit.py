import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.local_artifact_audit

ROOT = Path(__file__).parents[2]
ARTIFACT = ROOT / "artifacts/evaluations/v5-stage2-operation-receipts-v1.json"


def test_v5_stage2_operation_receipt_audit_passes() -> None:
    audit = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert audit["stage"] == "V5.2"
    assert audit["status"] == "passed"
    assert not audit["missing_files"]
    assert audit["release_gates"]["retry_reuses_one_operation_identity"]
    assert audit["release_gates"]["post_provider_cancellation_is_ambiguous"]
    assert audit["release_gates"]["graph_checkpoints_refresh_receipt_references"]
    assert audit["release_gates"]["external_model_calls"] == 0
    assert audit["release_gates"]["live_search_calls"] == 0


def test_v5_stage2_release_artifact_hashes_remain_a_snapshot() -> None:
    audit = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    for item in audit["release_artifacts"]:
        path = ROOT / item["path"]
        assert path.is_file()
        assert item["bytes"] > 0
        assert len(item["sha256"]) == 64
