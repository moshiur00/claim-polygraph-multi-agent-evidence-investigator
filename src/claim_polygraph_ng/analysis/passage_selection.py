"""Deterministic claim-focused selection from extracted page text."""

import re
from dataclasses import dataclass

_TOKEN = re.compile(r"[\w'-]+", re.UNICODE)
_BOUNDARY = re.compile(r"\n{2,}|(?<=[.!?])\s+(?=[A-Z0-9\"'])")
_DEPENDENT_CONTEXT = re.compile(
    r"^(?:but|however|although|therefore|thus|instead|this|that|these|those|it|they|"
    r"he|she|such|in contrast|by contrast|as a result)\b|"
    r"\b(?:not|no|never|only|except|unless|still|currently|formerly|previously|"
    r"approximately|about|at least|at most)\b",
    re.IGNORECASE,
)
_STOPWORDS = {
    "about", "after", "also", "been", "before", "being", "from", "have",
    "into", "more", "most", "that", "their", "then", "there", "these",
    "they", "this", "those", "when", "where", "which", "while", "with",
}


@dataclass(frozen=True)
class PassageSelection:
    text: str
    start_char: int
    end_char: int
    matched_terms: tuple[str, ...]


def select_claim_focused_passage(
    text: str,
    claim_text: str,
    *,
    maximum_chars: int = 1_600,
) -> PassageSelection:
    """Select the strongest contiguous claim-related window, fail-soft.

    Selection is lexical and does not establish truth, relevance or stance.
    Returned offsets always slice the supplied text exactly.
    """
    if maximum_chars < 200:
        raise ValueError("maximum passage length must be at least 200 characters")
    if not text:
        return PassageSelection("", 0, 0, ())
    terms = tuple(
        dict.fromkeys(
            token.casefold()
            for token in _TOKEN.findall(claim_text)
            if len(token) >= 4 and token.casefold() not in _STOPWORDS
        )
    )
    spans: list[tuple[int, int]] = []
    start = 0
    for boundary in _BOUNDARY.finditer(text):
        end = boundary.start()
        if text[start:end].strip():
            spans.append((start, end))
        start = boundary.end()
    if text[start:].strip():
        spans.append((start, len(text)))
    if not spans:
        spans = [(0, len(text))]

    def score(span: tuple[int, int]) -> tuple[int, float, int]:
        left, right = span
        lowered = text[left:right].casefold()
        matched = {term for term in terms if term in lowered}
        density = len(matched) / max(1, right - left)
        return len(matched), density, -left

    focus_index = max(range(len(spans)), key=lambda index: score(spans[index]))
    left, right = spans[focus_index]
    # Add only adjacent, claim-bearing context.  The previous implementation
    # greedily filled the window backwards and frequently reintroduced page
    # headers even after locating a clean relevant sentence.
    focus_terms = {
        term for term in terms if term in text[left:right].casefold()
    }
    focus_is_context_bearing = bool(
        _DEPENDENT_CONTEXT.search(text[left:right].strip())
    )
    for neighbour in (focus_index - 1, focus_index + 1):
        if neighbour < 0 or neighbour >= len(spans):
            continue
        candidate_left = min(left, spans[neighbour][0])
        candidate_right = max(right, spans[neighbour][1])
        if candidate_right - candidate_left > maximum_chars:
            continue
        neighbour_text = text[spans[neighbour][0] : spans[neighbour][1]].casefold()
        neighbour_terms = {term for term in terms if term in neighbour_text}
        neighbour_raw = text[spans[neighbour][0] : spans[neighbour][1]].strip()
        context_bearing = len(neighbour_raw) <= 500 and bool(
            _DEPENDENT_CONTEXT.search(neighbour_raw)
        )
        if neighbour_terms & focus_terms or context_bearing or focus_is_context_bearing:
            left, right = candidate_left, candidate_right
    if right - left > maximum_chars:
        lowered = text[left:right].casefold()
        positions = [lowered.find(term) for term in terms if term in lowered]
        anchor = min((item for item in positions if item >= 0), default=0)
        left = min(max(left, left + anchor - maximum_chars // 3), right - maximum_chars)
        right = left + maximum_chars
    selected = text[left:right].strip()
    actual_left = text.find(selected, left, right) if selected else left
    actual_right = actual_left + len(selected)
    matched = tuple(term for term in terms if term in selected.casefold())
    return PassageSelection(selected, actual_left, actual_right, matched)
