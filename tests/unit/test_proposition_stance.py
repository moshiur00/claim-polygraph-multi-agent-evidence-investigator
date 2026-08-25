from uuid import uuid4

from claim_polygraph_ng.analysis.proposition_stance import reassess_proposition_stance
from claim_polygraph_ng.domain import Evidence, EvidenceStance, MaterialProposition


def _pair(claim_text: str, passage: str, stance=EvidenceStance.QUALIFIES):
    claim_id = uuid4()
    proposition = MaterialProposition(
        proposition_id=uuid4(), claim_id=claim_id, text=claim_text
    )
    evidence = Evidence(
        claim_id=claim_id,
        source_id=uuid4(),
        chunk_id=uuid4(),
        passage=passage,
        passage_start_char=0,
        passage_end_char=len(passage),
        stance=stance,
        relevance_score=0.9,
    )
    return proposition, evidence


def test_direct_match_is_support_regardless_of_research_role_stance() -> None:
    proposition, evidence = _pair(
        "The European AI Act entered into force on 1 August 2024.",
        "The European AI Act entered into force on 1 August 2024.",
    )
    result = reassess_proposition_stance(proposition, evidence)
    assert result.effective_stance is EvidenceStance.SUPPORTS
    assert "persisted_stance_reclassified" in result.reason_codes


def test_weak_topical_match_fails_closed_to_context() -> None:
    proposition, evidence = _pair(
        "The ECB selected 2% because it is every European's favourite number.",
        "The European Central Bank unveiled ten shortlisted banknote designs.",
        EvidenceStance.SUPPORTS,
    )
    result = reassess_proposition_stance(proposition, evidence)
    assert result.effective_stance is EvidenceStance.CONTEXT


def test_absolute_claim_is_limited_by_explicit_exception() -> None:
    proposition, evidence = _pair(
        "Every provision of the EU AI Act applied immediately on 1 August 2024.",
        "The AI Act entered into force on 1 August 2024 and applies in phases, "
        "with some exceptions.",
        EvidenceStance.SUPPORTS,
    )
    result = reassess_proposition_stance(proposition, evidence)
    assert result.effective_stance in {
        EvidenceStance.CONTRADICTS,
        EvidenceStance.QUALIFIES,
    }


def test_conflicting_number_cannot_be_support() -> None:
    proposition, evidence = _pair(
        "SI has seven base units and only seven derived units with special names.",
        "SI has 7 base units and 22 coherent derived units with special names.",
        EvidenceStance.SUPPORTS,
    )
    result = reassess_proposition_stance(proposition, evidence)
    assert result.numerical_conflict
    assert result.effective_stance is not EvidenceStance.SUPPORTS


def test_unrelated_passage_negation_does_not_contradict_positive_claim() -> None:
    proposition, evidence = _pair(
        "The mission returned samples from the asteroid.",
        "The mission returned samples from the asteroid. Scientists did not "
        "open the sealed container until it reached the laboratory.",
        EvidenceStance.CONTRADICTS,
    )
    result = reassess_proposition_stance(proposition, evidence)
    assert result.effective_stance is EvidenceStance.SUPPORTS
