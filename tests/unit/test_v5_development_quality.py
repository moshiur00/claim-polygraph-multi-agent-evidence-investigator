from types import SimpleNamespace

from claim_polygraph_ng.evaluation.v5_development_quality import (
    aggregate_metrics,
    quality_taxonomy,
    report_observation,
)


def _case():
    annotation = SimpleNamespace(
        expected_verdict=SimpleNamespace(value="contradicted"),
        expected_review_route=SimpleNamespace(value="review_not_required"),
        verification_gold=SimpleNamespace(expected_state="contradicted"),
    )
    return SimpleNamespace(
        case_id="dev",
        human_annotation=annotation,
        evidence=(SimpleNamespace(url="https://example.gov/fact"),),
    )


def _report():
    return {
        "sources": [
            {
                "source_id": "s1",
                "url": "https://www.example.gov/fact",
                "canonical_url": "https://example.gov/fact",
            }
        ],
        "evidence": [{"source_id": "s1", "stance": "contradicts"}],
        "verification_packet": {
            "numerical_assertions": [{"state": "contradicted"}],
            "temporal_assertions": [],
        },
        "readiness": {"reason_codes": ["citation_audit_incomplete"]},
        "judgment_policy": {"enforced_label": "contradicted"},
        "effective_full_report_assurance": {
            "final_audit": {
                "findings": [
                    {
                        "material": True,
                        "critical": True,
                        "status": "supported",
                        "links": [{"evidence_id": "e1"}],
                    }
                ]
            }
        },
        "publication_decision": {
            "publication_allowed": False,
            "unsupported_critical_assertion_count": 1,
            "blocking_reasons": ["critical failure"],
        },
    }


def test_report_observation_uses_effective_canonical_artifacts():
    observation = report_observation(
        case=_case(),
        measurement={
            "investigation_id": "i1",
            "observed_verdict": "unsupported",
            "observed_review_required": True,
        },
        report=_report(),
    )
    assert observation["gold_origin_family_retrieved"] is True
    assert observation["contradictory_evidence_retrieved"] is True
    assert observation["verification_state_correct"] is True
    assert observation["supported_citation_link_count"] == 1


def test_aggregate_metrics_marks_unannotated_metrics_unmeasurable():
    observation = report_observation(
        case=_case(),
        measurement={
            "investigation_id": "i1",
            "observed_verdict": "unsupported",
            "observed_review_required": True,
        },
        report=_report(),
    )
    metrics = aggregate_metrics([observation])
    assert metrics["citation_precision"]["value"] == 1.0
    assert metrics["evidence_family_recall"]["value"] == 1.0
    assert metrics["verification_state_accuracy"]["value"] == 1.0
    assert metrics["primary_source_recall"]["status"] == "not_measurable"
    assert metrics["family_clustering_pairwise_f1"]["status"] == "not_measurable"


def test_quality_taxonomy_does_not_recommend_suppressing_safe_review():
    observation = report_observation(
        case=_case(),
        measurement={
            "investigation_id": "i1",
            "observed_verdict": "unsupported",
            "observed_review_required": True,
        },
        report=_report(),
    )
    taxonomy = quality_taxonomy([observation])
    assert taxonomy["false_positive_review_case_ids"] == ["dev"]
    assert "Do not suppress" in taxonomy["routing_conclusion"]
