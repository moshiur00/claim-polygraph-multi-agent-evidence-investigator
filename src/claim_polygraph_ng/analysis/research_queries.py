"""Deterministic, role-bounded research query planning.

Queries are retrieval hints only.  They do not imply an evidence stance and do
not authorize a role to approve evidence.
"""

import re

from claim_polygraph_ng.domain import ResearchRole

_TRAILING_PUNCTUATION = re.compile(r"[\s.!?]+$")


def _clean_claim(claim_text: str) -> str:
    """Return search-engine-friendly wording without changing claim semantics."""
    return _TRAILING_PUNCTUATION.sub("", " ".join(claim_text.split())).strip()


def build_research_queries(
    claim_text: str,
    role: ResearchRole,
    *,
    limit: int,
) -> tuple[str, ...]:
    """Return distinct role-specific queries within the assignment budget."""
    if limit <= 0:
        return ()
    claim = _clean_claim(claim_text)
    quoted = f'"{claim}"'
    variants = {
        ResearchRole.PRIMARY_SOURCE: (
            f"{claim} official source",
            f"{quoted} official",
            f"{claim} government agency university primary source",
        ),
        ResearchRole.GENERAL_EVIDENCE: (
            claim,
            quoted,
            f"{claim} evidence explanation",
        ),
        ResearchRole.ACADEMIC: (
            f"{claim} study evidence",
            f"{quoted} research",
            f"{claim} peer reviewed research systematic review",
        ),
        ResearchRole.FACT_CHECK: (
            f"{claim} fact check",
            f"{quoted} verification",
            f"{claim} fact-check verification",
        ),
        ResearchRole.CHALLENGER: (
            f"{claim} false myth correction",
            f"{claim} evidence against exception limitation",
            f"{claim} counterexample rebuttal correction",
            f"{quoted} false",
        ),
    }[role]
    distinct = tuple(dict.fromkeys(item[:1_000] for item in variants if item.strip()))
    return distinct[:limit]
