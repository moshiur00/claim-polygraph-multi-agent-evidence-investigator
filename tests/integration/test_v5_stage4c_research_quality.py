import asyncio
from uuid import uuid4

from claim_polygraph_ng.application.multi_agent_service import DeterministicResearchWorker
from claim_polygraph_ng.domain import (
    ROLE_PERMISSIONS,
    ResearchAssignment,
    ResearchRole,
    SearchResult,
    SourceType,
)
from claim_polygraph_ng.persistence import SQLiteResearchRepository


class QueryAwareOperations:
    def __init__(self) -> None:
        self.queries = []

    async def search(self, request, *, context=None):
        self.queries.append(request.query)
        ordinal = len(self.queries)
        return tuple(
            SearchResult(
                url=f"https://source-{ordinal}-{rank}.example/evidence",
                title=f"Source {ordinal}-{rank}",
                snippet="Relevant evidence",
                inline_content=(
                    f"The submitted claim is discussed by source {ordinal}, result {rank}."
                ),
                source_type=SourceType.OFFICIAL,
            )
            for rank in range(3)
        )


class DuplicateHostOperations:
    def __init__(self) -> None:
        self.calls = 0

    async def search(self, request, *, context=None):
        self.calls += 1
        return (
            SearchResult(
                url=f"https://repeated.example/result-{self.calls}",
                title="Repeated publisher",
                snippet="Relevant evidence",
                inline_content="The submitted claim is discussed by a repeated publisher.",
                source_type=SourceType.OTHER,
            ),
            SearchResult(
                url=f"https://independent-{self.calls}.example/evidence",
                title="Independent publisher",
                snippet="Relevant evidence",
                inline_content="The submitted claim is discussed by an independent publisher.",
                source_type=SourceType.OFFICIAL,
            ),
        )


def test_worker_uses_query_budget_and_round_robins_candidates(tmp_path) -> None:
    repository = SQLiteResearchRepository(tmp_path / "research.sqlite3")
    repository.initialize()
    operations = QueryAwareOperations()
    investigation_id = uuid4()
    component_id = uuid4()
    assignment = ResearchAssignment(
        investigation_id=investigation_id,
        parent_claim_id=component_id,
        component_id=component_id,
        claim_text="The submitted claim is false.",
        role=ResearchRole.CHALLENGER,
        round_number=1,
        requirement_ids=(uuid4(),),
        permissions=ROLE_PERMISSIONS[ResearchRole.CHALLENGER],
        query_limit=2,
        candidate_limit_per_query=2,
    )

    result = asyncio.run(
        DeterministicResearchWorker(repository).run(assignment, operations)
    )

    assert result.search_call_count == 2
    assert len(result.query_ids) == 2
    assert len(result.evidence_ids) == 2
    sources = repository.get_sources(result.source_ids)
    assert {str(item.url) for item in sources} == {
        "https://source-1-0.example/evidence",
        "https://source-2-0.example/evidence",
    }


def test_worker_prefers_distinct_hosts_within_existing_candidate_allowance(tmp_path) -> None:
    repository = SQLiteResearchRepository(tmp_path / "diverse.sqlite3")
    repository.initialize()
    operations = DuplicateHostOperations()
    component_id = uuid4()
    assignment = ResearchAssignment(
        investigation_id=uuid4(),
        parent_claim_id=component_id,
        component_id=component_id,
        claim_text="The submitted claim is false.",
        role=ResearchRole.CHALLENGER,
        round_number=1,
        requirement_ids=(uuid4(),),
        permissions=ROLE_PERMISSIONS[ResearchRole.CHALLENGER],
        query_limit=2,
        candidate_limit_per_query=2,
    )

    result = asyncio.run(
        DeterministicResearchWorker(repository).run(assignment, operations)
    )
    sources = repository.get_sources(result.source_ids)

    assert len(sources) == 2
    assert len({item.url.host for item in sources}) == 2
    evidence = repository.get_evidence(result.evidence_ids)
    assert all(item.chunk_id is not None for item in evidence)
    assert all(item.passage_start_char is not None for item in evidence)
    assert all(item.evidentiary_use.value == "qualified_observation" for item in evidence)
