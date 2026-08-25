from datetime import UTC, datetime

from claim_polygraph_ng.analysis import bridge_legacy_verification, verify_claim_context
from claim_polygraph_ng.domain import (
    AssertionVerificationState,
    AtomicClaim,
    Evidence,
    EvidenceStance,
    ExtractionStatus,
    InvestigationPlan,
    ResearchPath,
    Source,
    SourceType,
)


def test_exact_single_scalar_is_bound_to_approved_evidence() -> None:
    claim = AtomicClaim(
        text="The process lasts 24 hours.",
        quantities=("24 hours",),
        checkworthiness=1,
    )
    source = Source(
        url="https://example.org/report",
        canonical_url="https://example.org/report",
        title="Report",
        source_type=SourceType.OFFICIAL,
        extraction_status=ExtractionStatus.EXTRACTED,
        retrieved_at=datetime.now(UTC),
    )
    evidence = Evidence(
        claim_id=claim.claim_id,
        source_id=source.source_id,
        passage="The official measurement says the process lasts 24 hours.",
        stance=EvidenceStance.SUPPORTS,
        relevance_score=1,
    )
    plan = InvestigationPlan(
        claim_id=claim.claim_id,
        required_research_paths=(ResearchPath.PRIMARY, ResearchPath.CONTRADICTION),
        requires_numerical_check=True,
    )
    legacy = verify_claim_context(
        claim=claim,
        plan=plan,
        sources=(source,),
        evidence=(evidence,),
    )

    packet = bridge_legacy_verification(
        claim=claim,
        legacy=legacy,
        sources=(source,),
        evidence=(evidence,),
    )

    assert len(packet.numerical_assertions) == 1
    assertion = packet.numerical_assertions[0]
    assert assertion.state is AssertionVerificationState.VERIFIED
    assert assertion.evidence_ids == (evidence.evidence_id,)


def test_scalar_does_not_bind_a_different_or_unitless_evidence_number() -> None:
    claim = AtomicClaim(
        text="The process lasts 24 hours.",
        quantities=("24 hours",),
        checkworthiness=1,
    )
    source = Source(
        url="https://example.org/report",
        canonical_url="https://example.org/report",
        title="Report",
        source_type=SourceType.OFFICIAL,
        extraction_status=ExtractionStatus.EXTRACTED,
        retrieved_at=datetime.now(UTC),
    )
    evidence = Evidence(
        claim_id=claim.claim_id,
        source_id=source.source_id,
        passage="The report contains 24 observations and describes a 25 hour process.",
        stance=EvidenceStance.CONTEXT,
        relevance_score=1,
    )
    plan = InvestigationPlan(
        claim_id=claim.claim_id,
        required_research_paths=(ResearchPath.PRIMARY, ResearchPath.CONTRADICTION),
        requires_numerical_check=True,
    )
    legacy = verify_claim_context(
        claim=claim,
        plan=plan,
        sources=(source,),
        evidence=(evidence,),
    )

    packet = bridge_legacy_verification(
        claim=claim,
        legacy=legacy,
        sources=(source,),
        evidence=(evidence,),
    )

    assert packet.numerical_assertions[0].state is AssertionVerificationState.INSUFFICIENT


def test_qualitative_claim_does_not_inherit_plan_only_numerical_requirement() -> None:
    claim = AtomicClaim(
        text="The programme improved participant wellbeing.",
        checkworthiness=1,
    )
    source = Source(
        url="https://example.org/report",
        canonical_url="https://example.org/report",
        title="Report",
        source_type=SourceType.OFFICIAL,
        extraction_status=ExtractionStatus.EXTRACTED,
        retrieved_at=datetime.now(UTC),
    )
    evidence = Evidence(
        claim_id=claim.claim_id,
        source_id=source.source_id,
        passage="The report discusses participant wellbeing across 24 interviews.",
        stance=EvidenceStance.CONTEXT,
        relevance_score=0.8,
    )
    plan = InvestigationPlan(
        claim_id=claim.claim_id,
        required_research_paths=(ResearchPath.PRIMARY, ResearchPath.CONTRADICTION),
        requires_numerical_check=True,
    )
    legacy = verify_claim_context(
        claim=claim,
        plan=plan,
        sources=(source,),
        evidence=(evidence,),
    )

    packet = bridge_legacy_verification(
        claim=claim,
        legacy=legacy,
        sources=(source,),
        evidence=(evidence,),
    )

    assert packet.numerical_assertions == ()
    assert not any(finding.severity.value == "blocking" for finding in packet.findings)
