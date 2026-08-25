from claim_polygraph_ng.analysis import build_research_queries
from claim_polygraph_ng.domain import ResearchRole


def test_challenger_queries_use_full_budget_and_adversarial_terms() -> None:
    queries = build_research_queries(
        "The submitted claim is always true.",
        ResearchRole.CHALLENGER,
        limit=2,
    )

    assert len(queries) == 2
    assert all("contradiction:" not in item for item in queries)
    assert any("false" in item or "myth" in item for item in queries)
    assert any("exception" in item or "limitation" in item for item in queries)


def test_single_query_budget_does_not_spend_only_call_on_exact_phrase() -> None:
    query = build_research_queries(
        "Bats are birds rather than mammals.", ResearchRole.CHALLENGER, limit=1
    )[0]

    assert '"' not in query
    assert query.startswith("Bats are birds rather than mammals")
    assert "false" in query and "correction" in query


def test_challenger_third_query_targets_counterexamples_without_extra_calls() -> None:
    queries = build_research_queries(
        "The submitted claim is always true.",
        ResearchRole.CHALLENGER,
        limit=3,
    )

    assert len(queries) == 3
    assert "counterexample" in queries[2]
    assert "rebuttal" in queries[2]


def test_primary_and_general_queries_are_distinct_and_budget_bounded() -> None:
    primary = build_research_queries("A factual claim.", ResearchRole.PRIMARY_SOURCE, limit=2)
    general = build_research_queries("A factual claim.", ResearchRole.GENERAL_EVIDENCE, limit=2)

    assert len(primary) == len(general) == 2
    assert primary != general
    assert any("official source" in item for item in primary)
