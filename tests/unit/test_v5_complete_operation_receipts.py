"""V5.2 complete paid-operation identity and recovery tests."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from claim_polygraph_ng.application.investigation_service import InvestigationService
from claim_polygraph_ng.domain import AtomicClaim, ModelTask
from claim_polygraph_ng.domain.paid_operations import (
    PaidOperationKind,
    PaidReceiptStatus,
)
from claim_polygraph_ng.persistence import SQLiteInvestigationRepository
from claim_polygraph_ng.persistence.paid_operations import SQLitePaidOperationLedger
from claim_polygraph_ng.providers import (
    DeterministicModelProvider,
    DeterministicSearchProvider,
    IdempotentContentFetcher,
    IdempotentStructuredModelProvider,
)
from claim_polygraph_ng.retrieval import FetchedDocument


class CountingFetcher:
    provider_id = "metered-document-api"

    def __init__(self) -> None:
        self.calls = 0

    async def fetch(self, url: str) -> FetchedDocument:
        self.calls += 1
        return FetchedDocument(
            requested_url=url,
            final_url=url,
            status_code=200,
            content_type="text/html",
            text="A bounded fetched document.",
            byte_length=27,
            retrieved_at=datetime.now(UTC),
        )


class BlockingModelProvider:
    provider_id = "metered-blocking-model"
    model = "blocking-v1"

    def __init__(self) -> None:
        self.started = asyncio.Event()

    async def generate(self, *, task, response_model, inputs):
        self.started.set()
        await asyncio.Event().wait()


def test_fetch_result_is_replayed_without_a_second_remote_call(tmp_path) -> None:
    ledger = SQLitePaidOperationLedger(tmp_path / "receipts.db")
    fetcher = CountingFetcher()
    wrapped = IdempotentContentFetcher(
        fetcher=fetcher,
        ledger=ledger,
        investigation_id=uuid4(),
        node_id="execute_research",
        worker_id="fetch-worker",
    )

    first = asyncio.run(wrapped.fetch("https://example.com/evidence"))
    second = asyncio.run(wrapped.fetch("https://example.com/evidence"))

    assert first == second
    assert fetcher.calls == 1


def test_cancellation_after_provider_start_becomes_ambiguous(tmp_path) -> None:
    async def exercise() -> tuple[SQLitePaidOperationLedger, str]:
        ledger = SQLitePaidOperationLedger(tmp_path / "cancel.db")
        provider = BlockingModelProvider()
        wrapped = IdempotentStructuredModelProvider(
            provider=provider,
            ledger=ledger,
            investigation_id=uuid4(),
            node_id="normalize_claim",
            worker_id="cancel-worker",
        )
        inputs = {"claim_text": "A cancellation boundary claim."}
        operation_key = wrapped.operation_spec(
            task=ModelTask.NORMALIZE_CLAIM,
            response_model=AtomicClaim,
            inputs=inputs,
        ).operation_key
        task = asyncio.create_task(
            wrapped.generate(
                task=ModelTask.NORMALIZE_CLAIM,
                response_model=AtomicClaim,
                inputs=inputs,
            )
        )
        await provider.started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return ledger, operation_key

    ledger, operation_key = asyncio.run(exercise())
    receipt = ledger.get(operation_key)

    assert receipt is not None
    assert receipt.status is PaidReceiptStatus.AMBIGUOUS
    assert receipt.attempt_number == 1
    assert receipt.estimated_cost_upper_bound_usd is not None


def test_pre_provider_cancellation_is_terminal_and_has_no_attempt(tmp_path) -> None:
    ledger = SQLitePaidOperationLedger(tmp_path / "pre-call-cancel.db")
    provider = BlockingModelProvider()
    wrapped = IdempotentStructuredModelProvider(
        provider=provider,
        ledger=ledger,
        investigation_id=uuid4(),
        node_id="normalize_claim",
        worker_id="reserved-worker",
    )
    spec = wrapped.operation_spec(
        task=ModelTask.NORMALIZE_CLAIM,
        response_model=AtomicClaim,
        inputs={"claim_text": "A reserved operation."},
    )
    ledger.reserve(spec, worker_id="reserved-worker")

    receipt = ledger.cancel(spec.operation_key, worker_id="reserved-worker")

    assert receipt.status is PaidReceiptStatus.CANCELLED
    assert receipt.attempt_number == 0
    assert receipt.estimated_cost_upper_bound_usd is None


def test_wrapper_records_pre_provider_cancellation_without_calling_provider(
    tmp_path,
) -> None:
    ledger = SQLitePaidOperationLedger(tmp_path / "wrapper-pre-call-cancel.db")
    provider = BlockingModelProvider()

    def cancel_before_start() -> None:
        raise asyncio.CancelledError

    wrapped = IdempotentStructuredModelProvider(
        provider=provider,
        ledger=ledger,
        investigation_id=uuid4(),
        node_id="normalize_claim",
        worker_id="cancel-before-start-worker",
        before_provider_start=cancel_before_start,
    )
    inputs = {"claim_text": "A pre-provider cancellation claim."}
    spec = wrapped.operation_spec(
        task=ModelTask.NORMALIZE_CLAIM,
        response_model=AtomicClaim,
        inputs=inputs,
    )

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            wrapped.generate(
                task=ModelTask.NORMALIZE_CLAIM,
                response_model=AtomicClaim,
                inputs=inputs,
            )
        )

    receipt = ledger.get(spec.operation_key)
    assert receipt is not None
    assert receipt.status is PaidReceiptStatus.CANCELLED
    assert receipt.attempt_number == 0
    assert not provider.started.is_set()


def test_default_investigation_assigns_receipts_to_every_provider_call(tmp_path) -> None:
    receipts = SQLitePaidOperationLedger(tmp_path / "paid.db")
    repository = SQLiteInvestigationRepository(tmp_path / "investigations.db")
    service = InvestigationService(
        repository=repository,
        model_provider=DeterministicModelProvider(),
        search_provider=DeterministicSearchProvider(),
        paid_operation_ledger=receipts,
        receipt_guard_model=True,
        receipt_guard_search=True,
    )

    report = asyncio.run(service.investigate("A durable receipt coverage claim."))
    stored = receipts.list_receipts(report.investigation.investigation_id)
    provider_events = tuple(
        event
        for event in repository.list_events(report.investigation.investigation_id)
        if event.event_type.value == "provider_called"
    )

    assert stored
    assert {item.spec.kind for item in stored} == {
        PaidOperationKind.MODEL,
        PaidOperationKind.SEARCH,
    }
    assert all(item.status is PaidReceiptStatus.COMPLETED for item in stored)
    assert all("paid_operation_key" in event.details for event in provider_events)
    assert {event.details["paid_operation_key"] for event in provider_events} == {
        item.spec.operation_key for item in stored
    }
