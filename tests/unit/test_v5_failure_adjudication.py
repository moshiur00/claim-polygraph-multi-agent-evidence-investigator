from claim_polygraph_ng.evaluation.v5_failure_adjudication import (
    adjudicate_observation,
    aggregate_adjudications,
)


def test_adjudication_keeps_upstream_failures_distinct() -> None:
    observation = {
        "case_id": "DEV-1",
        "expected_verdict": "contradicted",
        "observed_verdict": "unsupported",
        "expected_review_required": False,
        "observed_review_required": True,
        "gold_origin_family_retrieved": False,
        "contradictory_evidence_retrieved": False,
        "citation_link_count": 3,
        "supported_citation_link_count": 1,
        "material_assertion_count": 2,
        "supported_material_assertion_count": 1,
        "verification_state_correct": False,
    }

    categories = adjudicate_observation(observation)

    assert "retrieval_origin_miss" in categories
    assert "challenger_evidence_miss" in categories
    assert "citation_binding_mismatch" in categories
    assert "verification_state_mismatch" in categories
    assert "verdict_reconciliation_mismatch" in categories
    assert "review_overroute" in categories


def test_aggregate_reports_exact_case_membership() -> None:
    observations = [
        {
            "case_id": "DEV-2",
            "expected_verdict": "supported",
            "observed_verdict": "supported",
            "gold_origin_family_retrieved": True,
            "contradictory_evidence_retrieved": False,
            "citation_link_count": 1,
            "supported_citation_link_count": 1,
            "material_assertion_count": 1,
            "supported_material_assertion_count": 1,
            "verification_state_correct": True,
            "expected_review_required": False,
            "observed_review_required": False,
        }
    ]

    assert aggregate_adjudications(observations) == {}
