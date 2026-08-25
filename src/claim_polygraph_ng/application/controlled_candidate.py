"""Fail-closed V5.4q development candidate admission boundary."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from claim_polygraph_ng.domain import (
    ControlledCandidateIntegrationPolicy,
    ControlledCandidateIntegrationRecord,
    ControlledCandidateIntegrationStatus,
    ShadowReconciliationObservation,
    ShadowReconciliationStatus,
)

V5_STAGE4P_RESULT_SHA256 = (
    "28e08f04e899b7067348693d8044e1e030072488cafdc30ace0bed8beaed2fe3"
)
_REQUIRED_GATES = (
    "adjudicated_candidate_accuracy",
    "annotation_coverage",
    "authoritative_non_interference",
    "candidate_unsafe_preferences",
    "distinct_approval_coverage",
    "human_confirmed_net_gain",
    "human_confirmed_regressions",
    "sealed_splits_untouched",
    "zero_external_operations",
)


class ControlledCandidateGateError(ValueError):
    """Raised when the frozen human-adjudication gate cannot be trusted."""


def load_controlled_candidate_policy(
    path: str | Path,
) -> ControlledCandidateIntegrationPolicy:
    """Load the exact frozen V5.4p result and convert it into a bounded policy."""
    source = Path(path)
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != V5_STAGE4P_RESULT_SHA256:
        raise ControlledCandidateGateError(
            "V5.4p gate hash does not match the frozen approved result"
        )
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ControlledCandidateGateError("V5.4p gate is not valid JSON") from error
    if payload.get("result_id") != "v5-stage4p-human-shadow-adjudication-v1":
        raise ControlledCandidateGateError("unexpected V5.4p result identity")
    if payload.get("stage") != "V5.4p" or payload.get("status") != "complete":
        raise ControlledCandidateGateError("V5.4p result is not complete")
    if payload.get("decision") != "eligible_for_controlled_candidate_integration":
        raise ControlledCandidateGateError("V5.4p did not authorize controlled admission")
    if payload.get("promotion_authorized") is not False:
        raise ControlledCandidateGateError("V5.4p must not claim production promotion")
    gates = payload.get("gates", {})
    if not all(gates.get(name) is True for name in _REQUIRED_GATES):
        raise ControlledCandidateGateError("one or more frozen V5.4p gates did not pass")
    boundaries = payload.get("boundaries", {})
    for name in (
        "model_calls",
        "provider_calls",
        "search_calls",
        "persisted_authoritative_mutations",
    ):
        if boundaries.get(name) != 0:
            raise ControlledCandidateGateError(f"V5.4p boundary failed: {name}")
    if boundaries.get("calibration_accessed") is not False:
        raise ControlledCandidateGateError("V5.4p accessed calibration data")
    if boundaries.get("held_out_accessed") is not False:
        raise ControlledCandidateGateError("V5.4p accessed held-out data")
    metrics = payload.get("metrics", {})
    if metrics.get("human_confirmed_regressions") != 0:
        raise ControlledCandidateGateError("V5.4p recorded a candidate regression")
    if metrics.get("candidate_unsafe_preferences") != 0:
        raise ControlledCandidateGateError("V5.4p recorded an unsafe preference")
    workbook_sha256 = payload.get("review", {}).get("workbook_sha256")
    return ControlledCandidateIntegrationPolicy(
        source_result_sha256=digest,
        source_workbook_sha256=workbook_sha256,
    )


def build_controlled_candidate_record(
    *,
    observation: ShadowReconciliationObservation,
    policy: ControlledCandidateIntegrationPolicy,
) -> ControlledCandidateIntegrationRecord:
    """Admit a shadow result to development comparison, never to authority."""
    identity = uuid5(
        NAMESPACE_URL,
        f"v5.4q:{observation.observation_id}:{policy.source_result_sha256}",
    )
    compatible = observation.algorithm_version == policy.allowed_algorithm_version
    evaluated = observation.status is ShadowReconciliationStatus.EVALUATED
    admitted = compatible and evaluated
    reasons: list[str] = ["v5_stage4p_human_gate_verified"]
    if not compatible:
        reasons.append("candidate_algorithm_not_frozen")
    elif not evaluated:
        reasons.append("candidate_not_evaluable")
    else:
        reasons.append("candidate_admitted_for_development_comparison")
    return ControlledCandidateIntegrationRecord(
        integration_id=identity,
        investigation_id=observation.investigation_id,
        claim_id=observation.claim_id,
        source_observation_id=observation.observation_id,
        status=(
            ControlledCandidateIntegrationStatus.ADMITTED
            if admitted
            else ControlledCandidateIntegrationStatus.WITHHELD
        ),
        authoritative_verdict=observation.authoritative_verdict,
        candidate_recommendation=(observation.candidate_verdict if admitted else None),
        authoritative_publication_status=(
            observation.authoritative_publication_status
        ),
        authoritative_review_required=observation.authoritative_review_required,
        reason_codes=tuple(reasons),
        development_comparison_allowed=admitted,
    )
