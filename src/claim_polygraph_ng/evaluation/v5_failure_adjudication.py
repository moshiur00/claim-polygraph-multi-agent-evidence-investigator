"""Deterministic V5 development-failure adjudication.

This module classifies already-exposed development observations.  It performs
no retrieval, model execution, review mutation, or access to sealed datasets.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any


def adjudicate_observation(observation: dict[str, Any]) -> tuple[str, ...]:
    """Return non-exclusive, evidence-backed failure categories for one case."""
    categories: list[str] = []
    expected = str(observation.get("expected_verdict") or "")
    observed = str(observation.get("observed_verdict") or "")

    if not observation.get("gold_origin_family_retrieved"):
        categories.append("retrieval_origin_miss")
    if expected == "contradicted" and not observation.get(
        "contradictory_evidence_retrieved"
    ):
        categories.append("challenger_evidence_miss")
    if int(observation.get("citation_link_count") or 0) > int(
        observation.get("supported_citation_link_count") or 0
    ):
        categories.append("citation_binding_mismatch")
    if int(observation.get("material_assertion_count") or 0) > int(
        observation.get("supported_material_assertion_count") or 0
    ):
        categories.append("material_citation_coverage_gap")
    if not observation.get("verification_state_correct"):
        categories.append("verification_state_mismatch")
    if expected != observed:
        categories.append("verdict_reconciliation_mismatch")
    if not observation.get("expected_review_required") and observation.get(
        "observed_review_required"
    ):
        categories.append("review_overroute")
    return tuple(categories)


def aggregate_adjudications(
    observations: Iterable[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Group case identifiers by deterministic failure category."""
    grouped: dict[str, list[str]] = defaultdict(list)
    for observation in observations:
        for category in adjudicate_observation(observation):
            grouped[category].append(str(observation["case_id"]))
    return {
        category: {"count": len(case_ids), "case_ids": sorted(case_ids)}
        for category, case_ids in sorted(grouped.items())
    }
