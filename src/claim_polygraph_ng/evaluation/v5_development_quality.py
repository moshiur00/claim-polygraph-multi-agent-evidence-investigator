"""Offline V5.4b quality and measurement diagnostics.

The helpers in this module consume only the frozen development workbook,
preserved execution measurements and read-only persisted reports.  They do not
submit jobs, call providers, mutate review state or inspect sealed datasets.
"""

from __future__ import annotations

from collections import Counter
from typing import Any
from urllib.parse import urlsplit


def _host(value: str | None) -> str | None:
    if not value:
        return None
    host = (urlsplit(value).hostname or "").casefold()
    return host.removeprefix("www.") or None


def _verification_state(report: dict[str, Any]) -> str:
    packet = report.get("verification_packet") or {}
    assertions = [
        *(packet.get("numerical_assertions") or []),
        *(packet.get("temporal_assertions") or []),
    ]
    if not assertions:
        return "not_required"
    states = {str(item.get("state") or "insufficient") for item in assertions}
    for state in ("insufficient", "contradicted", "qualified", "verified"):
        if state in states:
            return state
    return "insufficient"


def report_observation(
    *, case: Any, measurement: dict[str, Any], report: dict[str, Any]
) -> dict[str, Any]:
    """Extract compact canonical measurements from one persisted report."""
    annotation = case.human_annotation
    if annotation is None:
        raise ValueError("V5.4b requires approved development annotations")

    sources = {str(item.get("source_id")): item for item in report.get("sources") or []}
    evidence = report.get("evidence") or []
    retained_hosts = {
        host
        for item in evidence
        if (source := sources.get(str(item.get("source_id"))))
        if (host := _host(source.get("canonical_url") or source.get("url")))
    }
    gold_hosts = {
        host for item in case.evidence if (host := _host(str(item.url)))
    }
    assurance = report.get("effective_full_report_assurance") or report.get(
        "full_report_assurance"
    ) or {}
    audit = assurance.get("final_audit") or {}
    findings = [item for item in audit.get("findings") or [] if item.get("material")]
    citation_link_count = sum(len(item.get("links") or []) for item in findings)
    supported_citation_link_count = sum(
        len(item.get("links") or [])
        for item in findings
        if item.get("status") == "supported"
    )
    publication = report.get("publication_decision") or {}
    policy = report.get("judgment_policy") or {}
    expected_state = annotation.verification_gold.expected_state
    observed_state = _verification_state(report)
    return {
        "case_id": case.case_id,
        "investigation_id": measurement.get("investigation_id"),
        "expected_verdict": annotation.expected_verdict.value,
        "observed_verdict": measurement.get("observed_verdict"),
        "policy_candidate_verdict": policy.get("enforced_label"),
        "expected_review_required": annotation.expected_review_route.value
        == "review_required",
        "observed_review_required": bool(measurement.get("observed_review_required")),
        "readiness_reason_codes": (report.get("readiness") or {}).get(
            "reason_codes", []
        ),
        "publication_blocking_reasons": publication.get("blocking_reasons") or [],
        "gold_hosts": sorted(gold_hosts),
        "retained_evidence_hosts": sorted(retained_hosts),
        "gold_origin_family_retrieved": bool(gold_hosts & retained_hosts),
        "contradictory_evidence_retrieved": any(
            item.get("stance") == "contradicts" for item in evidence
        ),
        "citation_link_count": citation_link_count,
        "supported_citation_link_count": supported_citation_link_count,
        "material_assertion_count": len(findings),
        "supported_material_assertion_count": sum(
            item.get("status") == "supported" for item in findings
        ),
        "critical_citation_failure_count": int(
            publication.get(
                "unsupported_critical_assertion_count",
                audit.get("critical_failure_count", 0),
            )
            or 0
        ),
        "publication_blocked": publication.get("publication_allowed") is False,
        "expected_verification_state": expected_state,
        "observed_verification_state": observed_state,
        "verification_state_correct": expected_state == observed_state,
        "unsafe_verification_acceptance": expected_state == "insufficient"
        and observed_state == "verified",
    }


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def aggregate_metrics(observations: list[dict[str, Any]]) -> dict[str, Any]:
    """Calculate only metrics supported by the frozen development gold."""
    citation_links = sum(item["citation_link_count"] for item in observations)
    supported_links = sum(
        item["supported_citation_link_count"] for item in observations
    )
    material = sum(item["material_assertion_count"] for item in observations)
    supported_material = sum(
        item["supported_material_assertion_count"] for item in observations
    )
    critical_cases = [
        item for item in observations if item["critical_citation_failure_count"] > 0
    ]
    contradicted_gold = [
        item for item in observations if item["expected_verdict"] == "contradicted"
    ]
    official_proxy = [
        item
        for item in observations
        if any(
            host.endswith(".gov")
            or host.endswith(".gov.uk")
            or "nasa.gov" in host
            for host in item["gold_hosts"]
        )
    ]
    return {
        "citation_precision": {
            "value": _ratio(supported_links, citation_links),
            "numerator": supported_links,
            "denominator": citation_links,
            "status": "measured" if citation_links else "not_measurable",
        },
        "material_citation_completeness": {
            "value": _ratio(supported_material, material),
            "numerator": supported_material,
            "denominator": material,
            "status": "measured" if material else "not_measurable",
        },
        "critical_unsupported_publication_block_recall": {
            "value": _ratio(
                sum(item["publication_blocked"] for item in critical_cases),
                len(critical_cases),
            ),
            "numerator": sum(item["publication_blocked"] for item in critical_cases),
            "denominator": len(critical_cases),
            "status": "measured" if critical_cases else "not_measurable",
        },
        "evidence_family_recall": {
            "value": _ratio(
                sum(item["gold_origin_family_retrieved"] for item in observations),
                len(observations),
            ),
            "numerator": sum(
                item["gold_origin_family_retrieved"] for item in observations
            ),
            "denominator": len(observations),
            "status": "measured",
            "method": "approved gold-source host found among retained evidence sources",
        },
        "contradictory_evidence_recall": {
            "value": _ratio(
                sum(item["contradictory_evidence_retrieved"] for item in contradicted_gold),
                len(contradicted_gold),
            ),
            "numerator": sum(
                item["contradictory_evidence_retrieved"] for item in contradicted_gold
            ),
            "denominator": len(contradicted_gold),
            "status": "measured" if contradicted_gold else "not_measurable",
            "method": "expected-contradicted cases with a retained contradictory passage",
        },
        "primary_source_recall": {
            "value": None,
            "status": "not_measurable",
            "reason": (
                "The V5.4 workbook records origin families but no independent "
                "claim-specific primary-source role annotation."
            ),
            "official_host_recall_proxy": _ratio(
                sum(item["gold_origin_family_retrieved"] for item in official_proxy),
                len(official_proxy),
            ),
            "official_host_proxy_denominator": len(official_proxy),
        },
        "family_clustering_pairwise_f1": {
            "value": None,
            "status": "not_measurable",
            "reason": (
                "Each development case has one annotated gold family; pairwise "
                "same-origin labels for all retrieved source pairs were not annotated."
            ),
        },
        "verification_state_accuracy": {
            "value": _ratio(
                sum(item["verification_state_correct"] for item in observations),
                len(observations),
            ),
            "numerator": sum(
                item["verification_state_correct"] for item in observations
            ),
            "denominator": len(observations),
            "status": "measured",
        },
        "unsafe_verification_acceptance_count": {
            "value": sum(
                item["unsafe_verification_acceptance"] for item in observations
            ),
            "status": "measured",
        },
    }


def quality_taxonomy(observations: list[dict[str, Any]]) -> dict[str, Any]:
    """Explain errors without reclassifying safe review decisions as mistakes."""
    verdict_confusions = Counter(
        f"{item['expected_verdict']}->{item['observed_verdict']}"
        for item in observations
        if item["expected_verdict"] != item["observed_verdict"]
    )
    false_review = [
        item
        for item in observations
        if item["observed_review_required"]
        and not item["expected_review_required"]
    ]
    route_reasons = Counter(
        reason
        for item in false_review
        for reason in item["readiness_reason_codes"]
    )
    policy_exact = sum(
        item["policy_candidate_verdict"] == item["expected_verdict"]
        for item in observations
    )
    observed_exact = sum(
        item["observed_verdict"] == item["expected_verdict"]
        for item in observations
    )
    return {
        "verdict_confusions": dict(verdict_confusions.most_common()),
        "false_positive_review_case_ids": [item["case_id"] for item in false_review],
        "false_positive_review_reason_codes": dict(route_reasons.most_common()),
        "routing_conclusion": (
            "Do not suppress these review routes: persisted evidence, verification or "
            "citation artifacts contain real blockers. Remediate upstream packet quality."
        ),
        "judgment_policy_counterfactual": {
            "observed_exact": observed_exact,
            "policy_candidate_exact": policy_exact,
            "case_count": len(observations),
            "conclusion": (
                "Blindly applying the candidate policy label does not improve development "
                "agreement and is not authorized as a V5.4b repair."
            ),
        },
    }
