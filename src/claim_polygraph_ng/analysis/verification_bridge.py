"""Fail-closed bridge from legacy context checks to the Phase 6 packet."""

import re
from decimal import Decimal, InvalidOperation
from uuid import NAMESPACE_URL, uuid5

from claim_polygraph_ng.analysis.candidate_extraction import (
    VerificationCandidateKind,
    extract_verification_candidates,
)
from claim_polygraph_ng.analysis.comparative_verification import (
    construct_comparative_assertion,
)
from claim_polygraph_ng.analysis.compound_construction import construct_linked_assertions
from claim_polygraph_ng.analysis.construction_eligibility import (
    route_construction_eligibility,
)
from claim_polygraph_ng.analysis.numerical_verification import (
    NumericalEvidenceOperand,
    NumericalVerificationRequest,
    verify_numerical_assertion,
)
from claim_polygraph_ng.analysis.temporal_construction import (
    construct_temporal_comparison,
)
from claim_polygraph_ng.domain import (
    AssertionVerificationState,
    AtomicClaim,
    ConstructionEligibilityRoute,
    ContextVerification,
    DatePrecision,
    Evidence,
    NormalizedNumericValue,
    NumericalAssertionVerification,
    NumericComparator,
    NumericDimension,
    Source,
    TemporalAssertionVerification,
    TemporalEvidenceObservation,
    TemporalInstant,
    TemporalRelation,
    VerificationIssueFinding,
    VerificationIssueSeverity,
    VerificationPacketV2,
    VerificationReadinessImpact,
)

_UNITS = {
    "celsius": ("celsius", NumericDimension.TEMPERATURE),
    "days": ("day", NumericDimension.DURATION),
    "hours": ("hour", NumericDimension.DURATION),
    "kelvin": ("kelvin", NumericDimension.TEMPERATURE),
    "kilometres": ("kilometre", NumericDimension.DISTANCE),
    "metres": ("metre", NumericDimension.DISTANCE),
    "percent": ("percent", NumericDimension.PERCENTAGE),
    "pressure": ("kilopascal", NumericDimension.PRESSURE),
    "years": ("year_julian", NumericDimension.DURATION),
}


def bridge_legacy_verification(
    *,
    claim: AtomicClaim,
    legacy: ContextVerification,
    sources: tuple[Source, ...],
    evidence: tuple[Evidence, ...],
) -> VerificationPacketV2:
    """Record missing typed inputs explicitly; never upgrade string checks to proof."""
    evidence_ids = tuple(dict.fromkeys(item.evidence_id for item in evidence))
    required_numerical, required_temporal = _typed_requirement_basis(claim.text)
    construction, comparative_assertion, comparative_finding = (
        construct_comparative_assertion(claim=claim, evidence=evidence)
    )
    temporal_construction, temporal_assertion, temporal_finding = (
        construct_temporal_comparison(claim=claim, evidence=evidence)
    )
    packet_findings = (
        *(legacy.numerical.findings if required_numerical else ()),
        *(legacy.temporal.findings if required_temporal else ()),
        *((comparative_finding,) if comparative_finding else ()),
        *((temporal_finding,) if temporal_finding else ()),
    )
    numerical = ()
    if comparative_assertion is not None:
        numerical = (comparative_assertion,)
    elif scalar_assertion := _construct_exact_scalar(
        claim=claim,
        legacy=legacy,
        evidence=evidence,
    ):
        numerical = (scalar_assertion,)
    elif (
        construction is None
        and legacy.numerical.required
        and required_numerical
        and legacy.numerical.claim_values
    ):
        expected = _numeric_value(
            legacy.numerical.claim_values[0],
            legacy.numerical.claim_units[0] if legacy.numerical.claim_units else None,
        )
        if expected is not None:
            numerical = (
                NumericalAssertionVerification(
                    assertion_id=uuid5(NAMESPACE_URL, f"{claim.claim_id}/numerical/legacy"),
                    claim_id=claim.claim_id,
                    claim_text_span=claim.text,
                    comparator=NumericComparator.EQUAL,
                    expected_values=(expected,),
                    evidence_ids=evidence_ids,
                    state=AssertionVerificationState.INSUFFICIENT,
                    issues=(
                        "Legacy context provides strings, not typed evidence-bound operands.",
                    ),
                    limitations=("Stage 6 numerical verification was not guessed.",),
                    findings=(
                        *legacy.numerical.findings,
                        VerificationIssueFinding(
                            code="typed_numerical_operands_missing",
                            severity=VerificationIssueSeverity.BLOCKING,
                            message=(
                                "Legacy context provides strings, not typed "
                                "evidence-bound operands."
                            ),
                            recommended_action=(
                                "Extract typed operands with units and bind each operand to an "
                                "approved evidence passage."
                            ),
                            readiness_impact=VerificationReadinessImpact.HUMAN_REVIEW,
                            evidence_ids=evidence_ids,
                        ),
                    ),
                ),
            )
    temporal = (temporal_assertion,) if temporal_assertion is not None else ()
    if (
        temporal_assertion is None
        and temporal_construction is None
        and legacy.temporal.required
        and required_temporal
    ):
        publication_by_source = {
            source.source_id: source.publication_date
            for source in sources
            if source.publication_date is not None
        }
        observations = tuple(
            TemporalEvidenceObservation(
                evidence_id=item.evidence_id,
                publication_date=TemporalInstant(
                    value=publication_by_source[item.source_id],
                    precision=DatePrecision.DAY,
                ),
            )
            for item in evidence
            if item.source_id in publication_by_source
        )
        temporal = (
            TemporalAssertionVerification(
                assertion_id=uuid5(NAMESPACE_URL, f"{claim.claim_id}/temporal/legacy"),
                claim_id=claim.claim_id,
                claim_text_span=claim.text,
                relation=TemporalRelation.ACTIVE,
                reference_date=(
                    TemporalInstant(value=claim.reference_date, precision=DatePrecision.DAY)
                    if claim.reference_date
                    else None
                ),
                requires_reference_date=True,
                observations=observations,
                state=AssertionVerificationState.INSUFFICIENT,
                issues=(
                    "Legacy source dates do not establish typed effective dates or status facts.",
                ),
                limitations=("Publication dates were not treated as effective dates.",),
                findings=(
                    *legacy.temporal.findings,
                    VerificationIssueFinding(
                        code="effective_temporal_facts_missing",
                        severity=VerificationIssueSeverity.BLOCKING,
                        message=(
                            "Publication dates do not establish effective dates or status facts."
                        ),
                        recommended_action=(
                            "Retrieve approved evidence with an effective interval or explicitly "
                            "dated status observation."
                        ),
                        readiness_impact=VerificationReadinessImpact.HUMAN_REVIEW,
                        evidence_ids=tuple(item.evidence_id for item in observations),
                    ),
                ),
            ),
        )
    return VerificationPacketV2(
        claim_id=claim.claim_id,
        approved_evidence_ids=evidence_ids,
        numerical_assertions=numerical,
        temporal_assertions=temporal,
        comparative_constructions=((construction,) if construction else ()),
        temporal_constructions=(
            (temporal_construction,) if temporal_construction else ()
        ),
        limitations=(
            "Compatibility bridge is fail-closed until typed operands and temporal facts "
            "are extracted.",
        ),
        findings=packet_findings,
    )


def _typed_requirement_basis(claim_text: str) -> tuple[bool, bool]:
    """Confirm that a legacy requested check has a typed claim-side basis.

    Investigation plans are retrieval guidance and can over-request numerical
    or temporal checks.  Evidence-side numbers must never turn a qualitative
    claim into a verification requirement, so this gate examines only the
    submitted claim and the deterministic V4 eligibility contract.
    """
    extraction = extract_verification_candidates(claim_text)
    constructions = construct_linked_assertions(claim_text, extraction)
    routing = route_construction_eligibility(claim_text, extraction, constructions)
    active_ids = {
        candidate_id
        for decision in routing.decisions
        if decision.route is not ConstructionEligibilityRoute.NOT_APPLICABLE
        for candidate_id in decision.candidate_ids
    }
    active = tuple(
        candidate for candidate in extraction.candidates if candidate.candidate_id in active_ids
    )
    numerical = any(
        item.kind in {VerificationCandidateKind.VALUE, VerificationCandidateKind.RANK}
        for item in active
    )
    temporal = any(
        item.kind in {
            VerificationCandidateKind.DATE,
            VerificationCandidateKind.STATUS,
            VerificationCandidateKind.PROJECTION,
        }
        for item in active
    )
    return numerical, temporal


def _construct_exact_scalar(
    *,
    claim: AtomicClaim,
    legacy: ContextVerification,
    evidence: tuple[Evidence, ...],
) -> NumericalAssertionVerification | None:
    """Bind one explicit claim value to an identical evidence observation.

    This deliberately narrow path never chooses a nearby number and never
    infers a unit.  Broader comparisons, ranges and conversions remain owned by
    their typed constructors or assisted-review boundary.
    """
    claim_observations = legacy.numerical.claim_observations
    if len(claim_observations) != 1:
        return None
    claim_observation = claim_observations[0]
    expected = _numeric_value(
        claim_observation.normalized_text,
        claim_observation.unit_hint,
    )
    if expected is None or not _locally_binds_unit(
        claim.text,
        claim_observation.raw_text,
        claim_observation.unit_hint,
    ):
        return None
    evidence_by_id = {item.evidence_id: item for item in evidence}
    matches = tuple(
        item
        for item in legacy.numerical.evidence_observations
        if item.normalized_text == claim_observation.normalized_text
        and item.unit_hint == claim_observation.unit_hint
        and item.evidence_id is not None
        and item.evidence_id in evidence_by_id
        and _locally_binds_unit(
            evidence_by_id[item.evidence_id].passage,
            item.raw_text,
            item.unit_hint,
        )
    )
    if not matches:
        return None
    selected = matches[0]
    operand = _numeric_value(selected.normalized_text, selected.unit_hint)
    if operand is None:
        return None
    verified = verify_numerical_assertion(
        NumericalVerificationRequest(
            claim_id=claim.claim_id,
            claim_text_span=claim.text,
            comparator=NumericComparator.EQUAL,
            expected_values=(expected,),
            operands=(
                NumericalEvidenceOperand(
                    evidence_id=selected.evidence_id,
                    value=operand,
                    label=selected.raw_text,
                ),
            ),
        )
    )
    return verified.model_copy(
        update={
            "assertion_id": uuid5(
                NAMESPACE_URL,
                f"{claim.claim_id}/numerical/exact-scalar/{claim_observation.normalized_text}",
            ),
            "limitations": (
                *verified.limitations,
                "The claim contained one explicit value and an approved passage repeated "
                "the same typed value and unit.",
            ),
        }
    )


_LOCAL_UNIT_PATTERN = {
    "celsius": r"(?:\s*Â°\s*c|\s+degrees?\s+c(?:elsius)?|\s+celsius)",
    "days": r"\s+days?\b",
    "hours": r"\s+hours?\b",
    "kelvin": r"\s+(?:kelvin|k)\b",
    "kilometres": r"\s+(?:kilomet(?:er|re)s?|km)\b",
    "metres": r"\s+(?:met(?:er|re)s?)\b",
    "percent": r"\s*(?:%|percent(?:age)?)\b",
    "pressure": r"\s*(?:kpa|pascals?|atmospheres?|atm)\b",
    "years": r"\s+years?\b",
}


def _locally_binds_unit(text: str, raw_value: str, unit_hint: str | None) -> bool:
    if unit_hint is None:
        return True
    suffix = _LOCAL_UNIT_PATTERN.get(unit_hint)
    if suffix is None:
        return False
    return re.search(re.escape(raw_value) + suffix, text, re.IGNORECASE) is not None


def _numeric_value(value: str, unit_key: str | None) -> NormalizedNumericValue | None:
    try:
        parsed = Decimal(value.replace(",", ".").rstrip("%"))
    except InvalidOperation:
        return None
    unit, dimension = _UNITS.get(
        unit_key or "",
        (None, NumericDimension.DIMENSIONLESS),
    )
    return NormalizedNumericValue(value=parsed, unit=unit, dimension=dimension)
