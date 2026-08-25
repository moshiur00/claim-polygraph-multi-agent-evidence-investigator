"""Fail-closed proposition-level stance reassessment.

The research role that found a passage is not its evidentiary stance.  This
module provides a deliberately small, deterministic boundary for offline
evaluation and later controlled promotion.  Weak semantic matches remain
context rather than being converted into support or contradiction.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from claim_polygraph_ng.domain import Evidence, EvidenceStance, MaterialProposition

_TOKEN = re.compile(r"[a-z0-9]+", re.I)
_NEGATION = re.compile(
    r"\b(?:cannot|can.{0,4}t|does.{0,4}t|don.{0,4}t|did.{0,4}t|isn.{0,4}t|"
    r"aren.{0,4}t|not|never|no)\b",
    re.I,
)
_ABSOLUTE = re.compile(r"\b(?:all|always|every|exactly|immediately|never|only|none)\b", re.I)
_COUNTER = re.compile(
    r"\b(?:except(?:ion|ions)?|instead|rather than|in phases|staggered|"
    r"not all|not every|cannot|can't|doesn't|don't|didn't|isn't|aren't|never|no longer)\b",
    re.I,
)
_QUALIFIER = re.compile(
    r"\b(?:about|approximately|average|generally|in some|may|might|most|roughly|"
    r"sometimes|typically|usually|while|with some exceptions)\b",
    re.I,
)
_STOP = {
    "a", "an", "and", "are", "as", "at", "be", "because", "by", "for", "from",
    "has", "have", "in", "is", "it", "its", "of", "on", "or", "that", "the",
    "their", "this", "to", "was", "were", "while", "with",
}
_NUMBER_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "ten": "10", "twenty": "20", "twenty-two": "22", "thirty": "30",
}


@dataclass(frozen=True)
class PropositionStanceAssessment:
    """Auditable result of deterministic proposition/passage comparison."""

    original_stance: EvidenceStance
    effective_stance: EvidenceStance
    lexical_coverage: float
    polarity_aligned: bool
    numerical_conflict: bool
    reason_codes: tuple[str, ...]


def reassess_proposition_stance(
    proposition: MaterialProposition,
    evidence: Evidence,
) -> PropositionStanceAssessment:
    """Reassess one passage without using research role or expected verdict."""
    claim = proposition.text
    passage = evidence.passage
    claim_terms = _terms(claim)
    passage_terms = _terms(passage)
    coverage = len(claim_terms & passage_terms) / max(1, len(claim_terms))
    claim_negated = bool(_NEGATION.search(claim))
    passage_negated = bool(_NEGATION.search(passage))
    polarity_aligned = claim_negated == passage_negated
    claim_numbers = _numbers(claim)
    passage_numbers = _numbers(passage)
    exact_match = _normalized(claim) in _normalized(passage)
    exact_numeric_scope = bool(re.search(r"\b(?:only|exactly)\b", claim, re.I))
    numerical_conflict = bool(
        claim_numbers
        and passage_numbers
        and (
            not (claim_numbers & passage_numbers)
            or (exact_numeric_scope and bool(passage_numbers - claim_numbers))
        )
        and coverage >= 0.45
    )
    absolute = bool(_ABSOLUTE.search(claim))
    counter = bool(_COUNTER.search(passage))
    qualifier = bool(_QUALIFIER.search(passage))
    reasons: list[str] = []

    if exact_match:
        stance = EvidenceStance.SUPPORTS
        reasons.append("exact_proposition_match")
    elif coverage < 0.30:
        stance = EvidenceStance.CONTEXT
        reasons.append("weak_proposition_overlap")
    elif numerical_conflict:
        stance = EvidenceStance.QUALIFIES if coverage >= 0.65 else EvidenceStance.CONTEXT
        reasons.append("conflicting_or_incomplete_numeric_context")
    elif absolute and counter and coverage >= 0.45 and not polarity_aligned:
        stance = EvidenceStance.CONTRADICTS
        reasons.extend(("absolute_claim_counterexample", "polarity_mismatch"))
    elif absolute and counter and coverage >= 0.45:
        # A direct passage may support the central proposition while limiting
        # an absolute modifier.  Preserve that distinction as qualification.
        stance = EvidenceStance.QUALIFIES
        reasons.append("absolute_scope_qualified")
    elif (
        coverage >= 0.62
        or (claim_negated and passage_negated and coverage >= 0.45)
    ) and polarity_aligned and not numerical_conflict:
        stance = EvidenceStance.SUPPORTS
        reasons.append("direct_proposition_match")
    elif claim_negated and not passage_negated and coverage >= 0.75:
        # A positive passage can directly contradict an explicitly negated
        # proposition, but negation anywhere in a long passage is not enough
        # to contradict a positive proposition.  The latter commonly reflects
        # a caveat, quotation, or unrelated sentence in the retained capture.
        stance = EvidenceStance.CONTRADICTS
        reasons.append("polarity_mismatch")
    elif coverage >= 0.30 and (qualifier or counter or coverage >= 0.40):
        stance = EvidenceStance.QUALIFIES
        reasons.append("material_scope_qualification")
    else:
        stance = EvidenceStance.CONTEXT
        reasons.append("incomplete_proposition_match")

    if evidence.stance is not stance:
        reasons.append("persisted_stance_reclassified")
    return PropositionStanceAssessment(
        original_stance=evidence.stance,
        effective_stance=stance,
        lexical_coverage=round(coverage, 4),
        polarity_aligned=polarity_aligned,
        numerical_conflict=numerical_conflict,
        reason_codes=tuple(reasons),
    )


def evidence_with_reassessed_stance(
    proposition: MaterialProposition,
    evidence: Evidence,
) -> tuple[Evidence, PropositionStanceAssessment]:
    """Return an immutable evidence copy plus its assessment trace."""
    assessment = reassess_proposition_stance(proposition, evidence)
    return (
        evidence.model_copy(update={"stance": assessment.effective_stance}),
        assessment,
    )


def _terms(text: str) -> set[str]:
    return {
        _stem(token)
        for token in _TOKEN.findall(text.casefold())
        if token not in _STOP and not token.isdigit()
    }


def _stem(token: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(token) > len(suffix) + 3 and token.endswith(suffix):
            return token[: -len(suffix)]
    return token


def _numbers(text: str) -> set[str]:
    normalized = text.casefold().replace(",", "")
    values = set(re.findall(r"\b\d+(?:\.\d+)?\b", normalized))
    for word, value in _NUMBER_WORDS.items():
        if re.search(rf"\b{re.escape(word)}\b", normalized):
            values.add(value)
    return values


def _normalized(text: str) -> str:
    return " ".join(_TOKEN.findall(text.casefold()))
