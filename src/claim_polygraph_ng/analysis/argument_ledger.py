"""Deterministic argument ledger and bounded challenger construction."""

import hashlib
import re
from uuid import NAMESPACE_URL, uuid5

from claim_polygraph_ng.domain import (
    ArgumentLedger,
    AssertionVerificationState,
    AtomicClaim,
    ChallengeFinding,
    ChallengeKind,
    ChallengeSeverity,
    Evidence,
    EvidenceStance,
    InvestigationProvenance,
    MaterialProposition,
    PropositionArgument,
    PropositionResolution,
    PropositionScopeBinding,
    VerificationPacketV2,
)
from claim_polygraph_ng.domain.evidence_integrity import assess_evidence_integrity

_ABSOLUTE = re.compile(r"\b(all|always|every|exactly|never|only|no longer)\b", re.I)
_CAUSAL = re.compile(r"\b(cause[sd]?|caused by|leads? to|results? in|because)\b", re.I)
_INDIVIDUAL = re.compile(r"\b(every person|any person|everyone|all people)\b", re.I)
_TOKEN = re.compile(r"[a-z0-9]+", re.I)
_STOP = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "their",
    "this",
    "to",
    "was",
    "were",
    "with",
}


def build_argument_ledger(
    *,
    claim: AtomicClaim,
    evidence: tuple[Evidence, ...],
    verification: VerificationPacketV2 | None = None,
    provenance: InvestigationProvenance | None = None,
    propositions: tuple[MaterialProposition, ...] | None = None,
) -> ArgumentLedger:
    """Map approved artifacts to material propositions without generating facts."""
    if any(item.claim_id != claim.claim_id for item in evidence):
        raise ValueError("all evidence must reference the ledger claim")
    if verification is not None and verification.claim_id != claim.claim_id:
        raise ValueError("verification packet must reference the ledger claim")
    if provenance is not None and provenance.claim_id != claim.claim_id:
        raise ValueError("provenance packet must reference the ledger claim")
    propositions = propositions or (
        MaterialProposition(
            proposition_id=uuid5(NAMESPACE_URL, f"{claim.claim_id}/{claim.text}"),
            claim_id=claim.claim_id,
            text=claim.text,
        ),
    )
    integrity = {
        item.evidence_id: assess_evidence_integrity(
            item,
            claim_text=claim.text,
        )
        for item in evidence
    }
    eligible = tuple(item for item in evidence if integrity[item.evidence_id].argument_eligible)
    approved = tuple(dict.fromkeys(item.evidence_id for item in eligible))
    usable = tuple(item for item in eligible if item.relevance_score >= 0.5)
    bindings = _scope_bindings(propositions, usable, verification)
    evidence_by_id = {item.evidence_id: item for item in usable}
    numerical_by_id = {
        item.assertion_id: item
        for item in (verification.numerical_assertions if verification else ())
    }
    temporal_by_id = {
        item.assertion_id: item
        for item in (verification.temporal_assertions if verification else ())
    }
    arguments = []
    for binding in bindings:
        local_evidence = tuple(evidence_by_id[item] for item in binding.evidence_ids)
        stance_ids = {
            stance: tuple(item.evidence_id for item in local_evidence if item.stance is stance)
            for stance in EvidenceStance
        }
        verification_states = tuple(
            numerical_by_id[item].state for item in binding.numerical_assertion_ids
        ) + tuple(temporal_by_id[item].state for item in binding.temporal_assertion_ids)
        arguments.append(
            PropositionArgument(
                proposition_id=binding.proposition_id,
                resolution=_resolution(stance_ids, verification_states),
                supporting_evidence_ids=stance_ids[EvidenceStance.SUPPORTS],
                contradictory_evidence_ids=stance_ids[EvidenceStance.CONTRADICTS],
                qualifying_evidence_ids=stance_ids[EvidenceStance.QUALIFIES],
                contextual_evidence_ids=stance_ids[EvidenceStance.CONTEXT],
                numerical_assertion_ids=binding.numerical_assertion_ids,
                temporal_assertion_ids=binding.temporal_assertion_ids,
                unresolved_reasons=tuple(
                    dict.fromkeys(
                        (
                            *_unresolved_reasons(stance_ids, verification_states),
                            *binding.unresolved_reasons,
                        )
                    )
                ),
            )
        )
    arguments = tuple(arguments)
    findings = tuple(
        finding
        for proposition, argument in zip(propositions, arguments, strict=True)
        for finding in _challenge(proposition, argument, verification, provenance)
    )
    return ArgumentLedger(
        claim_id=claim.claim_id,
        approved_evidence_ids=approved,
        propositions=propositions,
        arguments=arguments,
        proposition_scope_bindings=bindings,
        challenge_findings=findings,
        provenance_requirement_state=(provenance.requirement_state.value if provenance else None),
        provenance_lower_bound=(
            provenance.confirmed_independent_lower_bound if provenance else None
        ),
        provenance_upper_bound=(
            provenance.possible_independent_upper_bound if provenance else None
        ),
        limitations=(
            "The ledger reorganizes approved artifacts and does not create evidence or facts.",
            "Contaminated, excluded, and discovery-only passages remain diagnostic records but "
            "cannot resolve a material proposition.",
            "Challenger rules identify review conditions, not verdict labels.",
        ),
    )


def _terms(text: str) -> set[str]:
    return {token for token in _TOKEN.findall(text.casefold()) if token not in _STOP}


def _best_proposition(text: str, propositions: tuple[MaterialProposition, ...]):
    terms = _terms(text)
    scored = sorted(
        (
            (len(terms & _terms(item.text)) / max(1, len(_terms(item.text))), item)
            for item in propositions
        ),
        key=lambda pair: pair[0],
        reverse=True,
    )
    if not scored or scored[0][0] < 0.20:
        return None
    if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.10:
        return None
    return scored[0][1]


def _scope_bindings(propositions, evidence, verification):
    evidence_map = {item.proposition_id: [] for item in propositions}
    numerical_map = {item.proposition_id: [] for item in propositions}
    temporal_map = {item.proposition_id: [] for item in propositions}
    unresolved = {item.proposition_id: [] for item in propositions}
    single = len(propositions) == 1
    for item in evidence:
        target = propositions[0] if single else _best_proposition(item.passage, propositions)
        if target is not None:
            evidence_map[target.proposition_id].append(item.evidence_id)
    for kind, assertions, target_map in (
        ("numerical", verification.numerical_assertions if verification else (), numerical_map),
        ("temporal", verification.temporal_assertions if verification else (), temporal_map),
    ):
        for assertion in assertions:
            target = (
                propositions[0]
                if single
                else _best_proposition(assertion.claim_text_span, propositions)
            )
            if target is None:
                for proposition in propositions:
                    unresolved[proposition.proposition_id].append(
                        f"A {kind} assertion could not be bound unambiguously to this proposition."
                    )
            else:
                scoped_evidence = set(evidence_map[target.proposition_id])
                assertion_evidence = (
                    set(assertion.evidence_ids)
                    if kind == "numerical"
                    else {observation.evidence_id for observation in assertion.observations}
                )
                resolved = assertion.state in {
                    AssertionVerificationState.VERIFIED,
                    AssertionVerificationState.CONTRADICTED,
                    AssertionVerificationState.QUALIFIED,
                }
                if resolved and assertion_evidence and not (
                    assertion_evidence & scoped_evidence
                ):
                    unresolved[target.proposition_id].append(
                        f"A resolved {kind} assertion cited evidence outside this proposition's "
                        "scope and was not bound."
                    )
                    continue
                target_map[target.proposition_id].append(assertion.assertion_id)
    return tuple(
        PropositionScopeBinding(
            proposition_id=item.proposition_id,
            evidence_ids=tuple(evidence_map[item.proposition_id]),
            numerical_assertion_ids=tuple(numerical_map[item.proposition_id]),
            temporal_assertion_ids=tuple(temporal_map[item.proposition_id]),
            binding_method=(
                "single_proposition"
                if single
                else "deterministic_lexical"
                if evidence_map[item.proposition_id]
                or numerical_map[item.proposition_id]
                or temporal_map[item.proposition_id]
                else "unresolved"
            ),
            unresolved_reasons=tuple(dict.fromkeys(unresolved[item.proposition_id])),
        )
        for item in propositions
    )


def _resolution(stance_ids, states) -> PropositionResolution:
    if AssertionVerificationState.CONTRADICTED in states:
        return PropositionResolution.CONTRADICTED
    if any(
        state in {AssertionVerificationState.QUALIFIED, AssertionVerificationState.ERROR}
        for state in states
    ):
        return PropositionResolution.QUALIFIED
    supports = bool(stance_ids[EvidenceStance.SUPPORTS])
    contradicts = bool(stance_ids[EvidenceStance.CONTRADICTS])
    qualifies = bool(stance_ids[EvidenceStance.QUALIFIES])
    if contradicts and not supports:
        return PropositionResolution.CONTRADICTED
    if qualifies or (supports and contradicts):
        return PropositionResolution.QUALIFIED
    if supports:
        return PropositionResolution.SUPPORTED
    return PropositionResolution.UNRESOLVED


def _unresolved_reasons(stance_ids, states) -> tuple[str, ...]:
    reasons = []
    if not any(
        stance_ids[stance] for stance in EvidenceStance if stance is not EvidenceStance.IRRELEVANT
    ):
        reasons.append("No relevant approved evidence resolves the proposition.")
    if any(
        state in {AssertionVerificationState.INSUFFICIENT, AssertionVerificationState.ERROR}
        for state in states
    ):
        reasons.append("A numerical or temporal verification remains unresolved.")
    return tuple(reasons)


def _challenge(proposition, argument, verification, provenance):
    findings = []
    if _ABSOLUTE.search(proposition.text) and argument.qualifying_evidence_ids:
        findings.append(
            _finding(
                proposition,
                ChallengeKind.ABSOLUTE_WORDING,
                ChallengeSeverity.MATERIAL,
                "Absolute wording is challenged by approved qualifying evidence.",
                argument.qualifying_evidence_ids,
            )
        )
    if _CAUSAL.search(proposition.text):
        findings.append(
            _finding(
                proposition,
                ChallengeKind.CAUSAL_OVERREACH,
                ChallengeSeverity.CAUTION,
                "Causal wording requires evidence that establishes causation, not association.",
                (*argument.supporting_evidence_ids, *argument.qualifying_evidence_ids),
            )
        )
    if _INDIVIDUAL.search(proposition.text):
        findings.append(
            _finding(
                proposition,
                ChallengeKind.POPULATION_TO_INDIVIDUAL,
                ChallengeSeverity.CAUTION,
                "Universal individual wording may exceed population-level evidence.",
                (*argument.supporting_evidence_ids, *argument.qualifying_evidence_ids),
            )
        )
    resolving_evidence_ids = (
        *argument.supporting_evidence_ids,
        *argument.contradictory_evidence_ids,
        *argument.qualifying_evidence_ids,
    )
    if not resolving_evidence_ids:
        findings.append(
            _finding(
                proposition,
                ChallengeKind.INSUFFICIENT_ELIGIBLE_EVIDENCE,
                ChallengeSeverity.BLOCKING,
                "The current eligible packet contains no evidence that can resolve the "
                "proposition.",
                (),
            )
        )
    elif not argument.contradictory_evidence_ids and not argument.qualifying_evidence_ids:
        findings.append(
            _finding(
                proposition,
                ChallengeKind.MISSING_COUNTEREVIDENCE,
                ChallengeSeverity.CAUTION,
                "The approved packet contains no contradictory or qualifying passage.",
                (),
            )
        )
    if verification and any(
        item.state in {AssertionVerificationState.INSUFFICIENT, AssertionVerificationState.ERROR}
        for item in verification.numerical_assertions
    ):
        findings.append(
            _finding(
                proposition,
                ChallengeKind.INCOMPLETE_NUMERICAL_CONTEXT,
                ChallengeSeverity.BLOCKING,
                "A required numerical assertion remains insufficient or errored.",
                (),
            )
        )
    if verification and any(
        item.state
        in {
            AssertionVerificationState.CONTRADICTED,
            AssertionVerificationState.INSUFFICIENT,
            AssertionVerificationState.ERROR,
        }
        for item in verification.temporal_assertions
    ):
        findings.append(
            _finding(
                proposition,
                ChallengeKind.TEMPORAL_MISMATCH,
                ChallengeSeverity.BLOCKING,
                "Temporal verification contradicts the assertion or remains unresolved.",
                (),
            )
        )
    if provenance and provenance.confirmed_independent_lower_bound < (
        provenance.required_independent_families
    ):
        findings.append(
            _finding(
                proposition,
                ChallengeKind.DEPENDENT_SOURCE_DIVERSITY,
                ChallengeSeverity.MATERIAL,
                "Confirmed independent evidence is below the required family count.",
                (),
            )
        )
    return findings


def _finding(proposition, kind, severity, rationale, evidence_ids):
    digest = hashlib.sha256(f"{proposition.proposition_id}/{kind.value}".encode()).hexdigest()
    return ChallengeFinding(
        finding_id=f"challenge-{digest[:16]}",
        proposition_id=proposition.proposition_id,
        kind=kind,
        severity=severity,
        rationale=rationale,
        evidence_ids=tuple(dict.fromkeys(evidence_ids)),
    )
