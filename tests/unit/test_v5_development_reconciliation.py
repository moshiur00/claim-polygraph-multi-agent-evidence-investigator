from claim_polygraph_ng.evaluation.v5_development_reconciliation import (
    binary_route_metrics,
    classification_metrics,
    failure_taxonomy,
)


def test_reconciliation_metrics_exclude_non_evaluable_cases():
    cases = [
        {
            "case_id": "a",
            "evaluable": True,
            "expected_verdict": "supported",
            "observed_verdict": "supported",
            "expected_review_required": True,
            "observed_review_required": True,
        },
        {
            "case_id": "b",
            "evaluable": True,
            "expected_verdict": "contradicted",
            "observed_verdict": "supported",
            "expected_review_required": False,
            "observed_review_required": True,
        },
        {
            "case_id": "c",
            "evaluable": False,
            "expected_verdict": "supported",
            "observed_verdict": None,
            "job_last_error": "Model output failed schema validation",
        },
    ]
    verdicts = classification_metrics(cases)
    routes = binary_route_metrics(
        cases,
        expected_field="expected_review_required",
        observed_field="observed_review_required",
    )
    assert verdicts["confusion_matrix"]["supported"]["supported"] == 1
    assert routes["true_positive"] == 1
    assert routes["false_positive"] == 1
    assert failure_taxonomy(cases) == {"model_schema_validation": ["c"]}


def test_failure_taxonomy_separates_known_stage4b_contract_defects():
    cases = [
        {
            "case_id": "date",
            "evaluable": False,
            "job_last_error": "Validation error reference_date input_value='today'",
        },
        {
            "case_id": "grounding",
            "evaluable": False,
            "job_last_error": (
                "Validation error for Verdict: label requires evidence identifiers"
            ),
        },
    ]

    assert failure_taxonomy(cases) == {
        "evidence_grounding_contract": ["grounding"],
        "relative_date_normalization": ["date"],
    }
