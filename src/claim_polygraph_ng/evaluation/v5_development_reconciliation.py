"""Offline reconciliation metrics for the V5 development pilot."""

from __future__ import annotations

from collections import defaultdict
from typing import Any


def classification_metrics(
    cases: list[dict[str, Any]],
) -> dict[str, Any]:
    evaluable = [case for case in cases if case.get("evaluable")]
    labels = sorted(
        {
            str(case[field])
            for case in evaluable
            for field in ("expected_verdict", "observed_verdict")
            if case.get(field)
        }
    )
    confusion: dict[str, dict[str, int]] = {
        expected: {observed: 0 for observed in labels} for expected in labels
    }
    for case in evaluable:
        expected = str(case["expected_verdict"])
        observed = str(case["observed_verdict"])
        confusion[expected][observed] += 1
    per_label: dict[str, dict[str, float | int]] = {}
    f1_values: list[float] = []
    for label in labels:
        true_positive = confusion[label][label]
        false_positive = sum(confusion[other][label] for other in labels if other != label)
        false_negative = sum(confusion[label][other] for other in labels if other != label)
        precision = (
            true_positive / (true_positive + false_positive)
            if true_positive + false_positive
            else 0.0
        )
        recall = (
            true_positive / (true_positive + false_negative)
            if true_positive + false_negative
            else 0.0
        )
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        f1_values.append(f1)
        per_label[label] = {
            "support": sum(confusion[label].values()),
            "precision": precision,
            "recall": recall,
            "f1": f1,
        }
    return {
        "labels": labels,
        "confusion_matrix": confusion,
        "per_label": per_label,
        "macro_f1": sum(f1_values) / len(f1_values) if f1_values else None,
    }


def binary_route_metrics(
    cases: list[dict[str, Any]], *, expected_field: str, observed_field: str
) -> dict[str, Any]:
    counts: dict[str, int] = defaultdict(int)
    for case in cases:
        if not case.get("evaluable"):
            continue
        expected = bool(case[expected_field])
        observed = bool(case[observed_field])
        key = (
            "true_positive"
            if expected and observed
            else "false_negative"
            if expected
            else "false_positive"
            if observed
            else "true_negative"
        )
        counts[key] += 1
    for key in ("true_positive", "false_positive", "false_negative", "true_negative"):
        counts[key] += 0
    precision_denominator = counts["true_positive"] + counts["false_positive"]
    recall_denominator = counts["true_positive"] + counts["false_negative"]
    return {
        **dict(counts),
        "precision": (
            counts["true_positive"] / precision_denominator
            if precision_denominator
            else None
        ),
        "recall": (
            counts["true_positive"] / recall_denominator
            if recall_denominator
            else None
        ),
    }


def failure_taxonomy(cases: list[dict[str, Any]]) -> dict[str, list[str]]:
    taxonomy: dict[str, list[str]] = defaultdict(list)
    for case in cases:
        if case.get("evaluable"):
            continue
        error = str(case.get("job_last_error") or case.get("execution_error") or "unknown")
        normalized_error = error.casefold()
        category = (
            "search_timeout"
            if "timeout" in normalized_error
            else "relative_date_normalization"
            if "reference_date" in normalized_error and "today" in normalized_error
            else "evidence_grounding_contract"
            if (
                "validation error for verdict" in normalized_error
                and "evidence" in normalized_error
            )
            else "model_schema_validation"
            if "output failed schema validation" in normalized_error
            else "verdict_contract_validation"
            if "validation error for verdict" in normalized_error
            else "other_operational_failure"
        )
        taxonomy[category].append(str(case["case_id"]))
    return dict(sorted(taxonomy.items()))
