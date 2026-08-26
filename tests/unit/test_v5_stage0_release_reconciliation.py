import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.local_artifact_audit

ROOT = Path(__file__).parents[2]
ARTIFACT = ROOT / "artifacts/evaluations/v5-stage0-release-reconciliation-v1.json"


def test_v5_stage0_release_reconciliation_passes() -> None:
    audit = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert audit["stage"] == "V5.0"
    assert audit["status"] == "passed"
    assert audit["v5_feature_work_authorized"]
    assert not audit["missing_files"]
    assert audit["release_gates"]["publication_guardrails_remain_fail_closed"]
    assert audit["release_gates"]["historical_evaluation_results_were_not_rerun_or_rewritten"]
    assert audit["release_gates"]["model_calls"] == 0
    assert audit["release_gates"]["search_calls"] == 0


def test_v5_stage0_release_artifact_hashes_remain_a_snapshot() -> None:
    audit = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    for item in audit["release_artifacts"]:
        path = ROOT / item["path"]
        assert path.is_file()
        assert item["bytes"] > 0
        assert len(item["sha256"]) == 64
