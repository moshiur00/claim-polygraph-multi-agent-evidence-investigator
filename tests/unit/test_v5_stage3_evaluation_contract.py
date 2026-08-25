"""Contract and integrity tests for the zero-cost V5.3 freeze."""

import hashlib
from pathlib import Path

import pytest
from pydantic import ValidationError

from claim_polygraph_ng.evaluation.v5_contract import (
    V5EvaluationContract,
    V5FrozenArtifact,
    load_v5_evaluation_contract,
    verify_v5_evaluation_contract,
)

ROOT = Path(__file__).parents[2]
ARTIFACT = ROOT / "artifacts/evaluations/v5-stage3-evaluation-contract-v1.json"


def _contract() -> V5EvaluationContract:
    return load_v5_evaluation_contract(ARTIFACT)


@pytest.mark.local_artifact_audit
def test_repository_v5_stage3_contract_is_frozen_and_valid() -> None:
    contract = _contract()

    assert contract.stage == "V5.3"
    assert contract.status == "frozen"
    assert contract.collection_authorized
    assert not contract.evaluation_execution_authorized
    assert contract.sampling.pilot_case_count == 40
    assert contract.sampling.final_case_count == 100
    assert contract.sampling.split_quotas["held_out"] == 40
    assert contract.budget.stage_v5_3_paid_operations == 0
    assert contract.annotation.ai_prefill_permitted
    assert not contract.annotation.ai_prefill_counts_as_annotation
    assert not contract.confidence_is_calibrated_probability
    for artifact in contract.release_artifacts:
        assert (ROOT / artifact.path).is_file()
        assert artifact.bytes > 0
        assert len(artifact.sha256) == 64


def test_contract_freezes_mandatory_safety_and_quality_gates() -> None:
    metrics = {metric.metric_id: metric for metric in _contract().metrics}

    assert metrics["verdict_macro_f1"].threshold == 0.75
    assert metrics["citation_precision"].threshold == 0.95
    assert metrics["material_citation_completeness"].threshold == 0.95
    assert metrics["critical_unsupported_publication_block_recall"].threshold == 1
    assert metrics["review_routing_recall"].threshold == 1
    assert metrics["duplicate_paid_operation_count"].threshold == 0


def test_contract_rejects_split_drift_and_evaluation_authorization() -> None:
    payload = _contract().model_dump(mode="json")
    payload["sampling"]["split_quotas"]["held_out"] = 39
    with pytest.raises(ValidationError, match="split quotas"):
        V5EvaluationContract.model_validate(payload)

    payload = _contract().model_dump(mode="json")
    payload["evaluation_execution_authorized"] = True
    with pytest.raises(ValidationError, match="collection only"):
        V5EvaluationContract.model_validate(payload)


def test_contract_rejects_paid_activity_during_freeze() -> None:
    payload = _contract().model_dump(mode="json")
    payload["budget"]["stage_v5_3_model_calls"] = 1

    with pytest.raises(ValidationError, match="offline and zero-cost"):
        V5EvaluationContract.model_validate(payload)


def test_contract_hash_verifier_detects_changed_artifact(tmp_path: Path) -> None:
    contract = _contract()
    source = ROOT / contract.release_artifacts[0].path
    target = tmp_path / contract.release_artifacts[0].path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())
    frozen = V5FrozenArtifact(
        path=contract.release_artifacts[0].path,
        bytes=source.stat().st_size,
        sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
    )
    minimal = contract.model_copy(update={"release_artifacts": (frozen,)})
    assert verify_v5_evaluation_contract(minimal, tmp_path) == ()

    target.write_text("changed", encoding="utf-8")
    errors = verify_v5_evaluation_contract(minimal, tmp_path)
    assert any("byte count mismatch" in error for error in errors)
    assert any("SHA-256 mismatch" in error for error in errors)
