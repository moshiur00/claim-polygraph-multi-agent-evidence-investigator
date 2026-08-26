from uuid import uuid4

from claim_polygraph_ng.domain import (
    ArgumentLedger,
    MaterialProposition,
    PropositionArgument,
    PropositionResolution,
    VerdictLabel,
)
from claim_polygraph_ng.evaluation.v5_stance_verification_remediation import (
    reconcile_scoped_label,
)


def _ledger(resolution: PropositionResolution, *, supports=(), contradicts=(), qualifies=()):
    claim_id = uuid4()
    proposition_id = uuid4()
    approved = (*supports, *contradicts, *qualifies)
    return ArgumentLedger(
        claim_id=claim_id,
        approved_evidence_ids=approved,
        propositions=(
            MaterialProposition(
                proposition_id=proposition_id,
                claim_id=claim_id,
                text="A material proposition.",
            ),
        ),
        arguments=(
            PropositionArgument(
                proposition_id=proposition_id,
                resolution=resolution,
                supporting_evidence_ids=supports,
                contradictory_evidence_ids=contradicts,
                qualifying_evidence_ids=qualifies,
            ),
        ),
    )


def test_reconciliation_does_not_preserve_historical_supported_variant() -> None:
    assert reconcile_scoped_label(
        ledger=_ledger(PropositionResolution.SUPPORTED),
        claim_text="A material proposition.",
        has_temporal_requirement=False,
    ) is VerdictLabel.SUPPORTED


def test_support_plus_qualification_is_mostly_supported() -> None:
    assert reconcile_scoped_label(
        ledger=_ledger(
            PropositionResolution.QUALIFIED,
            supports=(uuid4(),),
            qualifies=(uuid4(),),
        ),
        claim_text="A material proposition.",
        has_temporal_requirement=False,
    ) is VerdictLabel.MOSTLY_SUPPORTED


def test_weak_qualification_does_not_override_stronger_direct_support() -> None:
    assert reconcile_scoped_label(
        ledger=_ledger(
            PropositionResolution.QUALIFIED,
            supports=(uuid4(),),
            qualifies=(uuid4(),),
        ),
        claim_text="A material proposition.",
        has_temporal_requirement=False,
        strongest_support_coverage=0.90,
        strongest_qualification_coverage=0.50,
    ) is VerdictLabel.SUPPORTED


def test_epistemically_unbounded_unresolved_claim_is_unverifiable() -> None:
    assert reconcile_scoped_label(
        ledger=_ledger(PropositionResolution.UNRESOLVED),
        claim_text="One pleasant day proves the future will remain pleasant.",
        has_temporal_requirement=True,
    ) is VerdictLabel.UNVERIFIABLE
