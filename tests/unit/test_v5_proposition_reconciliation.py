"""Tests for the V5.4k offline reconciliation boundary."""

from claim_polygraph_ng.analysis.judgment_policy import allowed_labels_for_resolution
from claim_polygraph_ng.domain import PropositionResolution, VerdictLabel
from claim_polygraph_ng.evaluation.v5_proposition_reconciliation import oracle_resolution


def test_every_v5_label_is_representable_by_oracle_resolution() -> None:
    for label in VerdictLabel:
        resolution = oracle_resolution(label)
        assert label in allowed_labels_for_resolution(resolution)


def test_mostly_supported_is_available_without_collapsing_to_mixed() -> None:
    assert VerdictLabel.MOSTLY_SUPPORTED in allowed_labels_for_resolution(
        PropositionResolution.SUPPORTED
    )
    assert VerdictLabel.MOSTLY_SUPPORTED in allowed_labels_for_resolution(
        PropositionResolution.QUALIFIED
    )
