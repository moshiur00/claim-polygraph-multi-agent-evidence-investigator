from claim_polygraph_ng.evaluation.v5_verdict_path_audit import (
    build_verdict_path_audit,
    classify_path_observation,
    diagnostic_label_match,
)


def _observation(**updates):
    value = {
        "case_id": "V5-DEV-X",
        "expected_verdict": "contradicted",
        "observed_verdict": "unsupported",
        "policy_candidate_verdict": "contradicted",
        "gold_origin_family_retrieved": False,
        "contradictory_evidence_retrieved": False,
        "verification_state_correct": False,
        "expected_review_required": False,
        "observed_review_required": True,
        "publication_blocked": True,
    }
    value.update(updates)
    return value


def test_path_classification_keeps_causal_stages_distinct() -> None:
    stages = classify_path_observation(_observation())
    assert "retrieval" in stages
    assert "challenger" in stages
    assert "verification" in stages
    assert "model_judgment" in stages
    assert "deterministic_policy_candidate" not in stages
    assert "review_routing" in stages
    assert "publication_gate" in stages


def test_adjacent_label_diagnostic_does_not_change_exact_gold() -> None:
    assert diagnostic_label_match("supported", "mostly_supported") is True
    assert diagnostic_label_match("unsupported", "unverifiable") is True
    assert diagnostic_label_match("supported", "mixed") is False


def test_audit_rejects_blind_policy_application_and_dataset_comparison() -> None:
    observation = _observation()
    audit = build_verdict_path_audit(
        pre_v5_baseline={
            "verdict_accuracy": 0.9,
            "cases": [{"case_id": "CPNG-001"}],
        },
        current_run={"status": "completed_reduced_scope"},
        quality_audit={"observations": [observation], "metrics": {}},
        v5_history=[],
    )
    assert audit["comparability"]["overlapping_case_ids"] == []
    assert audit["policy_counterfactual"]["repairs"] == ["V5-DEV-X"]
    assert audit["policy_counterfactual"]["safe_to_apply_blindly"] is False
    assert audit["decision"] == "block_additional_paid_replay_pending_causal_remediation"
