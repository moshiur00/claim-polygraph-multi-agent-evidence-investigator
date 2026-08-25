from claim_polygraph_ng.analysis.citation_assurance import _material_clauses, _sentences


def test_numbered_prefix_is_attached_to_following_report_sentence() -> None:
    sentences = _sentences("1. The convention entered into force in 1921.")

    assert sentences == ("1. The convention entered into force in 1921.",)
    assert _material_clauses("1.") == ()
