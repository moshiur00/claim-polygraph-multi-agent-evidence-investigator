from claim_polygraph_ng.analysis import select_claim_focused_passage


def test_selects_claim_focused_text_instead_of_navigation_chrome() -> None:
    chrome = "Home Subscribe Login Contact Accessibility " * 40
    relevant = (
        "Water expands when it freezes because its crystal structure occupies "
        "more volume than liquid water."
    )
    page = f"{chrome}\n\n{relevant}\n\n{chrome}"

    selection = select_claim_focused_passage(
        page,
        "Water expands when it freezes.",
        maximum_chars=500,
    )

    assert relevant in selection.text
    assert "Home Subscribe Login" not in selection.text
    assert len(selection.text) <= 500
    assert page[selection.start_char : selection.end_char] == selection.text
    assert {"water", "expands", "freezes"} <= set(selection.matched_terms)


def test_selection_is_bounded_when_page_has_no_sentence_boundaries() -> None:
    page = "navigation " * 1_000
    selection = select_claim_focused_passage(page, "unmatched factual claim", maximum_chars=300)

    assert len(selection.text) <= 300
    assert page[selection.start_char : selection.end_char] == selection.text


def test_preserves_adjacent_negation_and_qualification_context() -> None:
    page = (
        "Water expands when it freezes because ice forms an open lattice. "
        "However, this does not establish that every other liquid contracts."
    )

    selection = select_claim_focused_passage(
        page,
        "Water expands when it freezes, while every other liquid contracts.",
        maximum_chars=500,
    )

    assert "Water expands" in selection.text
    assert "does not establish" in selection.text


def test_oversized_single_line_keeps_claim_anchor() -> None:
    page = "navigation " * 300 + "The Moon is Earth's natural satellite. " + "footer " * 300
    selection = select_claim_focused_passage(
        page, "The Moon is Earth's natural satellite.", maximum_chars=300
    )

    assert "Moon is Earth's natural satellite" in selection.text
