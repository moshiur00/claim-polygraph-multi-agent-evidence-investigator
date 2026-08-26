"""Bounded shared execution substrate for Phase 4 research roles."""

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID

from claim_polygraph_ng.analysis.social_urls import classify_social_url
from claim_polygraph_ng.domain import (
    ResearchAssignment,
    ResearchResult,
    SearchRequest,
    SearchResult,
)
from claim_polygraph_ng.domain.telemetry import MetricName, SpanKind
from claim_polygraph_ng.persistence.paid_operations import SQLitePaidOperationLedger
from claim_polygraph_ng.persistence.research import SQLiteResearchRepository
from claim_polygraph_ng.providers import (
    IdempotentContentFetcher,
    IdempotentSearchProvider,
    SearchProvider,
)
from claim_polygraph_ng.retrieval import ContentFetcher, FetchedDocument
from claim_polygraph_ng.telemetry import TelemetryCollector


class ResearchWorker(Protocol):
    """Execute one role using only shared, policy-enforcing operations."""

    async def run(
        self,
        assignment: ResearchAssignment,
        operations: "SharedResearchOperations",
    ) -> ResearchResult: ...


@dataclass(frozen=True)
class ResearchOperationContext:
    """Durable identity supplied by a coordinator-issued assignment."""

    investigation_id: UUID
    node_id: str
    worker_id: str


class SharedResearchOperations:
    """Coalesce identical in-flight work and reuse successful durable results."""

    def __init__(
        self,
        *,
        repository: SQLiteResearchRepository,
        search_provider: SearchProvider,
        fetcher: ContentFetcher,
        telemetry: TelemetryCollector | None = None,
        paid_operation_ledger: SQLitePaidOperationLedger | None = None,
        receipt_guard_search: bool = False,
        receipt_guard_fetch: bool = False,
    ) -> None:
        self._repository = repository
        self._search_provider = search_provider
        self._fetcher = fetcher
        self._telemetry = telemetry
        self._paid_operation_ledger = paid_operation_ledger
        self._receipt_guard_search = receipt_guard_search
        self._receipt_guard_fetch = receipt_guard_fetch
        if (receipt_guard_search or receipt_guard_fetch) and paid_operation_ledger is None:
            raise ValueError("receipt-guarded research requires a paid-operation ledger")
        self._search_tasks: dict[str, asyncio.Task[tuple[SearchResult, ...]]] = {}
        self._fetch_tasks: dict[str, asyncio.Task[FetchedDocument]] = {}
        self._task_lock = asyncio.Lock()

    async def search(
        self,
        request: SearchRequest,
        *,
        context: ResearchOperationContext | None = None,
    ) -> tuple[SearchResult, ...]:
        cache_key = _search_cache_key(self._search_provider.provider_id, request)
        cached = self._repository.get_search(cache_key)
        if cached is not None:
            return cached
        task = await self._shared_task(
            self._search_tasks,
            cache_key,
            lambda: self._search_and_store(cache_key, request, context),
        )
        return await task

    async def fetch(
        self,
        url: str,
        *,
        context: ResearchOperationContext | None = None,
    ) -> FetchedDocument:
        if classify_social_url(url) is not None:
            raise ValueError(
                "generic research fetch is prohibited for classified social URLs"
            )
        cache_key = _fetch_cache_key(self._fetcher.provider_id, url)
        cached = self._repository.get_fetch(cache_key)
        if cached is not None:
            return cached
        task = await self._shared_task(
            self._fetch_tasks,
            cache_key,
            lambda: self._fetch_and_store(cache_key, url, context),
        )
        return await task

    async def _search_and_store(
        self,
        cache_key: str,
        request: SearchRequest,
        context: ResearchOperationContext | None,
    ) -> tuple[SearchResult, ...]:
        provider = self._search_provider
        if self._receipt_guard_search:
            if context is None:
                raise ValueError("paid-capable search requires a durable operation context")
            assert self._paid_operation_ledger is not None
            provider = IdempotentSearchProvider(
                provider=self._search_provider,
                ledger=self._paid_operation_ledger,
                investigation_id=context.investigation_id,
                node_id=context.node_id,
                worker_id=context.worker_id,
            )
        started = time.perf_counter()
        try:
            if self._telemetry is None:
                results = await provider.search(request)
            else:
                with self._telemetry.span(
                    "provider.search",
                    SpanKind.PROVIDER,
                    attributes={
                        "provider.id": self._search_provider.provider_id,
                        "research.path": request.research_path.value,
                    },
                ):
                    results = await provider.search(request)
        except Exception:
            if self._telemetry is not None:
                self._telemetry.metric(
                    MetricName.PROVIDER_FAILURE,
                    1,
                    "failure",
                    attributes={"provider.id": self._search_provider.provider_id},
                )
            raise
        if self._telemetry is not None:
            self._telemetry.metric(
                MetricName.PROVIDER_LATENCY_MS,
                (time.perf_counter() - started) * 1_000,
                "ms",
                attributes={"provider.id": self._search_provider.provider_id},
            )
        self._repository.save_search(cache_key, results)
        return results

    async def _fetch_and_store(
        self,
        cache_key: str,
        url: str,
        context: ResearchOperationContext | None,
    ) -> FetchedDocument:
        fetcher = self._fetcher
        if self._receipt_guard_fetch:
            if context is None:
                raise ValueError("paid-capable fetch requires a durable operation context")
            assert self._paid_operation_ledger is not None
            fetcher = IdempotentContentFetcher(
                fetcher=self._fetcher,
                ledger=self._paid_operation_ledger,
                investigation_id=context.investigation_id,
                node_id=context.node_id,
                worker_id=context.worker_id,
            )
        document = await fetcher.fetch(url)
        self._repository.save_fetch(cache_key, document)
        return document

    async def _shared_task(self, tasks: dict, key: str, factory) -> asyncio.Task:
        async with self._task_lock:
            task = tasks.get(key)
            if task is None:
                task = asyncio.create_task(factory())
                tasks[key] = task
                task.add_done_callback(lambda _completed: tasks.pop(key, None))
            return task


class ResearchExecutor:
    """Run compatible assignments concurrently and checkpoint every result."""

    def __init__(
        self,
        *,
        repository: SQLiteResearchRepository,
        operations: SharedResearchOperations,
        worker: ResearchWorker,
        maximum_concurrency: int,
        telemetry: TelemetryCollector | None = None,
    ) -> None:
        if maximum_concurrency < 1:
            raise ValueError("maximum_concurrency must be positive")
        self._repository = repository
        self._operations = operations
        self._worker = worker
        self._semaphore = asyncio.Semaphore(maximum_concurrency)
        self._telemetry = telemetry

    async def execute(
        self,
        assignments: tuple[ResearchAssignment, ...],
    ) -> tuple[ResearchResult, ...]:
        """Return input-ordered results regardless of task completion order."""
        tasks = tuple(asyncio.create_task(self._execute_one(item)) for item in assignments)
        return tuple(await asyncio.gather(*tasks))

    async def _execute_one(self, assignment: ResearchAssignment) -> ResearchResult:
        stored = self._repository.get_result(assignment.assignment_id)
        if stored is not None:
            return stored
        async with self._semaphore:
            started = time.perf_counter()
            try:
                if self._telemetry is None:
                    result = await self._worker.run(assignment, self._operations)
                else:
                    with self._telemetry.span(
                        "agent.research",
                        SpanKind.AGENT,
                        attributes={
                            "agent.role": assignment.role.value,
                            "agent.round": assignment.round_number,
                        },
                    ):
                        result = await self._worker.run(assignment, self._operations)
                if (
                    result.assignment_id != assignment.assignment_id
                    or result.role is not assignment.role
                    or result.component_id != assignment.component_id
                ):
                    raise ValueError("worker result does not match its assignment identity")
                result = result.model_copy(
                    update={"duration_seconds": time.perf_counter() - started}
                )
            except Exception as exc:
                result = ResearchResult(
                    assignment_id=assignment.assignment_id,
                    role=assignment.role,
                    component_id=assignment.component_id,
                    query_ids=(),
                    search_call_count=0,
                    fetch_call_count=0,
                    model_call_count=0,
                    estimated_cost_usd=0.0,
                    duration_seconds=time.perf_counter() - started,
                    failure_reason=f"{type(exc).__name__}: {exc}",
                )
            self._repository.save_result(result)
            if self._telemetry is not None:
                self._telemetry.metric(
                    MetricName.EVIDENCE_YIELD,
                    len(result.evidence_ids),
                    "evidence",
                    attributes={"agent.role": assignment.role.value},
                )
            return result


def _search_cache_key(provider_id: str, request: SearchRequest) -> str:
    normalized = {
        "provider_id": provider_id,
        "query": " ".join(request.query.casefold().split()),
        "research_path": request.research_path.value,
        "maximum_results": request.maximum_results,
    }
    return _sha256_json(normalized)


def _fetch_cache_key(provider_id: str, url: str) -> str:
    return _sha256_json(
        {
            "provider_id": provider_id,
            "canonical_url": _canonicalize_url(url),
        }
    )


def _canonicalize_url(url: str) -> str:
    parsed = urlsplit(url)
    host = (parsed.hostname or "").casefold()
    port = parsed.port
    netloc = host
    if port and not (
        (parsed.scheme.casefold() == "http" and port == 80)
        or (parsed.scheme.casefold() == "https" and port == 443)
    ):
        netloc = f"{host}:{port}"
    path = parsed.path or "/"
    query = urlencode(sorted(parse_qsl(parsed.query, keep_blank_values=True)))
    return urlunsplit((parsed.scheme.casefold(), netloc, path, query, ""))


def _sha256_json(value: dict) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()
