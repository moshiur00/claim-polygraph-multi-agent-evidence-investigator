"""V5.4l proposition-scoped reconciliation behind a shadow-only boundary."""

from __future__ import annotations

import re
from uuid import NAMESPACE_URL, uuid5

from claim_polygraph_ng.analysis.argument_ledger import build_argument_ledger
from claim_polygraph_ng.analysis.proposition_stance import evidence_with_reassessed_stance
from claim_polygraph_ng.domain.argument import ArgumentLedger, PropositionResolution
from claim_polygraph_ng.domain.enums import EvidenceStance, VerdictLabel
from claim_polygraph_ng.domain.investigation import Investigation
from claim_polygraph_ng.domain.models import AtomicClaim, Evidence, Verdict
from claim_polygraph_ng.domain.provenance import InvestigationProvenance
from claim_polygraph_ng.domain.publication import AuthoritativePublicationDecision
from claim_polygraph_ng.domain.shadow_reconciliation import (
    ShadowReconciliationObservation,
    ShadowReconciliationStatus,
    ShadowStanceObservation,
)
from claim_polygraph_ng.domain.verification import VerificationPacketV2

_EPISTEMICALLY_UNBOUNDED = re.compile(
    r"\b(?:proves?|will remain|forever|impossible to know)\b", re.I
)
_HISTORICAL_ABSOLUTE = re.compile(r"\b(?:every|all|immediately|no longer)\b", re.I)
_APPROXIMATE = re.compile(r"\b(?:about|approximately|roughly|around)\b", re.I)
_MISLEADING_ABSOLUTE = re.compile(r"\b(?:all|every|only|never)\b", re.I)


def reconcile_scoped_label(
    *,
    ledger: ArgumentLedger,
    claim_text: str,
    has_temporal_requirement: bool,
    qualifying_evidence_count: int = 0,
    has_numerical_conflict: bool = False,
    strongest_support_coverage: float = 0.0,
    strongest_qualification_coverage: float = 0.0,
) -> VerdictLabel:
    """Derive the frozen V5.4l counterfactual label."""
    material = {item.proposition_id: item.material for item in ledger.propositions}
    arguments = tuple(item for item in ledger.arguments if material[item.proposition_id])
    resolutions = {item.resolution for item in arguments}
    if len(resolutions) > 1:
        return VerdictLabel.MIXED
    resolution = next(iter(resolutions))
    if resolution is PropositionResolution.SUPPORTED:
        return VerdictLabel.SUPPORTED
    if resolution is PropositionResolution.CONTRADICTED:
        if has_temporal_requirement and _HISTORICAL_ABSOLUTE.search(claim_text):
            return VerdictLabel.OUTDATED
        return VerdictLabel.CONTRADICTED
    if resolution is PropositionResolution.QUALIFIED:
        supports = any(item.supporting_evidence_ids for item in arguments)
        contradicts = any(item.contradictory_evidence_ids for item in arguments)
        qualifies = any(item.qualifying_evidence_ids for item in arguments)
        if supports and contradicts:
            return VerdictLabel.MIXED
        if supports and qualifies:
            if strongest_support_coverage >= strongest_qualification_coverage + 0.15:
                return VerdictLabel.SUPPORTED
            return VerdictLabel.MOSTLY_SUPPORTED
        if has_temporal_requirement and _HISTORICAL_ABSOLUTE.search(claim_text):
            return VerdictLabel.OUTDATED
        if has_numerical_conflict and re.search(r"\band\s+only\b", claim_text, re.I):
            return VerdictLabel.MIXED
        if has_numerical_conflict and _MISLEADING_ABSOLUTE.search(claim_text):
            return VerdictLabel.MISLEADING
        if _APPROXIMATE.search(claim_text) or qualifying_evidence_count >= 2:
            return VerdictLabel.MOSTLY_SUPPORTED
        if _MISLEADING_ABSOLUTE.search(claim_text):
            return VerdictLabel.MISLEADING
        return VerdictLabel.MIXED
    if _EPISTEMICALLY_UNBOUNDED.search(claim_text):
        return VerdictLabel.UNVERIFIABLE
    return VerdictLabel.UNSUPPORTED


def build_shadow_reconciliation_observation(
    *,
    investigation: Investigation,
    claim: AtomicClaim,
    evidence: tuple[Evidence, ...],
    verification: VerificationPacketV2,
    provenance: InvestigationProvenance | None,
    authoritative_ledger: ArgumentLedger,
    authoritative_verdict: Verdict,
    publication: AuthoritativePublicationDecision,
) -> ShadowReconciliationObservation:
    """Evaluate V5.4l without returning any authoritative control signal."""
    identity = uuid5(
        NAMESPACE_URL,
        f"v5.4n:{investigation.investigation_id}:{claim.claim_id}:v5.4l-shadow-v1",
    )
    if len(authoritative_ledger.propositions) != 1:
        return ShadowReconciliationObservation(
            observation_id=identity,
            investigation_id=investigation.investigation_id,
            claim_id=claim.claim_id,
            status=ShadowReconciliationStatus.NOT_EVALUABLE,
            authoritative_verdict=authoritative_verdict.label,
            verdict_changed=False,
            authoritative_publication_status=publication.status,
            authoritative_review_required=publication.human_review_required,
            proposition_count=len(authoritative_ledger.propositions),
            evidence_count=len(evidence),
            stance_reclassification_count=0,
            reason_codes=("compound_scope_not_empirically_promoted",),
        )

    proposition = authoritative_ledger.propositions[0]
    approved = set(authoritative_ledger.approved_evidence_ids)
    scoped_evidence = tuple(item for item in evidence if item.evidence_id in approved)
    pairs = tuple(
        evidence_with_reassessed_stance(proposition, item) for item in scoped_evidence
    )
    candidate_evidence = tuple(item for item, _ in pairs)
    assessments = tuple(assessment for _, assessment in pairs)
    candidate_ledger = build_argument_ledger(
        claim=claim,
        evidence=candidate_evidence,
        verification=verification,
        provenance=provenance,
        propositions=authoritative_ledger.propositions,
    )
    candidate = reconcile_scoped_label(
        ledger=candidate_ledger,
        claim_text=claim.text,
        has_temporal_requirement=bool(verification.temporal_assertions),
        qualifying_evidence_count=sum(
            item.effective_stance is EvidenceStance.QUALIFIES for item in assessments
        ),
        has_numerical_conflict=any(item.numerical_conflict for item in assessments),
        strongest_support_coverage=max(
            (
                item.lexical_coverage
                for item in assessments
                if item.effective_stance is EvidenceStance.SUPPORTS
            ),
            default=0.0,
        ),
        strongest_qualification_coverage=max(
            (
                item.lexical_coverage
                for item in assessments
                if item.effective_stance is EvidenceStance.QUALIFIES
            ),
            default=0.0,
        ),
    )
    trace = tuple(
        ShadowStanceObservation(
            evidence_id=item.evidence_id,
            original_stance=assessment.original_stance,
            candidate_stance=assessment.effective_stance,
            lexical_coverage=assessment.lexical_coverage,
            polarity_aligned=assessment.polarity_aligned,
            numerical_conflict=assessment.numerical_conflict,
            reason_codes=assessment.reason_codes,
        )
        for item, assessment in zip(scoped_evidence, assessments, strict=True)
    )
    return ShadowReconciliationObservation(
        observation_id=identity,
        investigation_id=investigation.investigation_id,
        claim_id=claim.claim_id,
        status=ShadowReconciliationStatus.EVALUATED,
        authoritative_verdict=authoritative_verdict.label,
        candidate_verdict=candidate,
        verdict_changed=candidate is not authoritative_verdict.label,
        authoritative_publication_status=publication.status,
        authoritative_review_required=publication.human_review_required,
        proposition_count=1,
        evidence_count=len(scoped_evidence),
        stance_reclassification_count=sum(
            item.original_stance is not item.candidate_stance for item in trace
        ),
        stance_observations=trace,
        candidate_argument_ledger=candidate_ledger,
        reason_codes=(
            "candidate_differs_from_authoritative"
            if candidate is not authoritative_verdict.label
            else "candidate_matches_authoritative",
        ),
    )


def build_shadow_reconciliation_observation_safe(
    **inputs: object,
) -> ShadowReconciliationObservation:
    """Never allow a development shadow failure to alter authoritative execution."""
    try:
        return build_shadow_reconciliation_observation(**inputs)  # type: ignore[arg-type]
    except Exception as error:  # the error is data in this observational boundary
        investigation = inputs["investigation"]
        claim = inputs["claim"]
        ledger = inputs["authoritative_ledger"]
        verdict = inputs["authoritative_verdict"]
        publication = inputs["publication"]
        assert isinstance(investigation, Investigation)
        assert isinstance(claim, AtomicClaim)
        assert isinstance(ledger, ArgumentLedger)
        assert isinstance(verdict, Verdict)
        assert isinstance(publication, AuthoritativePublicationDecision)
        identity = uuid5(
            NAMESPACE_URL,
            f"v5.4n:{investigation.investigation_id}:{claim.claim_id}:v5.4l-shadow-v1",
        )
        return ShadowReconciliationObservation(
            observation_id=identity,
            investigation_id=investigation.investigation_id,
            claim_id=claim.claim_id,
            status=ShadowReconciliationStatus.NOT_EVALUABLE,
            authoritative_verdict=verdict.label,
            verdict_changed=False,
            authoritative_publication_status=publication.status,
            authoritative_review_required=publication.human_review_required,
            proposition_count=len(ledger.propositions),
            evidence_count=len(inputs.get("evidence", ())),  # type: ignore[arg-type]
            stance_reclassification_count=0,
            reason_codes=(f"candidate_evaluation_failed:{type(error).__name__}",),
        )
