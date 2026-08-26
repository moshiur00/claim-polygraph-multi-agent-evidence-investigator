"""Narrow V5 quality corrections that preserve fail-closed safeguards."""

from __future__ import annotations

import re

from claim_polygraph_ng.analysis.proposition_stance import (
    PropositionStanceAssessment,
    evidence_with_reassessed_stance,
)
from claim_polygraph_ng.domain import (
    AtomicClaim,
    ClaimType,
    Evidence,
    EvidenceStance,
    InvestigationPlan,
    MaterialProposition,
    ResearchPath,
    SourceType,
)

TARGETED_QUALITY_VERSION = "v5-stage4ze-targeted-quality-v1"

_BROAD_OR_RISK_SENSITIVE = re.compile(
    r"\b(?:all|every|never|none|cause[sd]?|because|leads? to|"
    r"election|vaccine|treatment|diagnos(?:is|ed)|fatal|illegal|lawful)\b",
    re.IGNORECASE,
)
_EXPLICIT_QUALIFICATION_LABEL = re.compile(
    r"\bqualif(?:y|ies|ied|ication)\s*:", re.IGNORECASE
)


def normalize_independence_plan(
    claim: AtomicClaim,
    plan: InvestigationPlan,
) -> InvestigationPlan:
    """Use one family only for a bounded, stable, official-source fact.

    This is a planning requirement, not a statement that one source proves a
    claim. Contradiction research remains mandatory and every later evidence,
    citation, verification and publication gate remains in force.
    """
    if plan.claim_id != claim.claim_id:
        raise ValueError("investigation plan must reference the normalized claim")
    if plan.minimum_independent_families <= 1:
        return plan
    stable_shape = (
        claim.claim_type is ClaimType.FACTUAL
        and not claim.quantities
        and claim.reference_date is None
        and not claim.ambiguities
        and not _BROAD_OR_RISK_SENSITIVE.search(claim.text)
    )
    official_path = (
        ResearchPath.PRIMARY in plan.required_research_paths
        and bool(
            set(plan.required_source_types)
            & {SourceType.OFFICIAL, SourceType.PRIMARY_DOCUMENT}
        )
    )
    if not (stable_shape and official_path):
        return plan
    return plan.model_copy(update={"minimum_independent_families": 1})


def correct_explicit_affirmation_stances(
    proposition: MaterialProposition,
    evidence: tuple[Evidence, ...],
) -> tuple[tuple[Evidence, ...], tuple[PropositionStanceAssessment, ...]]:
    """Correct only strong support/qualification false positives.

    Other candidate reclassifications remain untouched. In particular this
    boundary cannot erase contradiction, context, or numerical conflicts.
    """
    corrected: list[Evidence] = []
    traces: list[PropositionStanceAssessment] = []
    for item in evidence:
        candidate, assessment = evidence_with_reassessed_stance(proposition, item)
        strong_affirmation = (
            item.stance is EvidenceStance.QUALIFIES
            and assessment.effective_stance is EvidenceStance.SUPPORTS
            and assessment.polarity_aligned
            and not assessment.numerical_conflict
            and not _EXPLICIT_QUALIFICATION_LABEL.search(item.passage)
            and assessment.lexical_coverage >= 0.62
            and bool(
                {"exact_proposition_match", "direct_proposition_match"}
                & set(assessment.reason_codes)
            )
        )
        corrected.append(candidate if strong_affirmation else item)
        if strong_affirmation:
            traces.append(assessment)
    return tuple(corrected), tuple(traces)
