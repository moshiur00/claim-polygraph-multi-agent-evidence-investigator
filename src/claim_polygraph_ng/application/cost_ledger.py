"""Deterministic reconstruction of canonical per-investigation cost and telemetry."""

from __future__ import annotations

from collections import defaultdict
from uuid import UUID

from claim_polygraph_ng.domain.investigation import TraceEvent, TraceEventType
from claim_polygraph_ng.domain.paid_operations import (
    CostBillingBasis,
    CostLedgerSource,
    InvestigationCostLedgerEntry,
    InvestigationCostTelemetryLedger,
    PaidOperationKind,
    PaidOperationReceipt,
    PaidReceiptStatus,
    PaidUsageDisposition,
)


def build_investigation_cost_ledger(
    *,
    investigation_id: UUID,
    events: tuple[TraceEvent, ...],
    receipts: tuple[PaidOperationReceipt, ...] = (),
    checkpoint_search_calls: int = 0,
    retrieval_provider: str = "unknown-search-provider",
    search_uses_external_plan: bool = False,
) -> InvestigationCostTelemetryLedger:
    """Rebuild one stable ledger without reading process-wide telemetry counters."""
    receipt_entries = tuple(
        _receipt_entry(item)
        for item in receipts
        if item.attempt_number > 0
    )
    receipt_keys = {item.spec.operation_key for item in receipts}
    trace_entries = _trace_entries(events, receipt_keys=receipt_keys)
    recorded_search_calls = sum(
        item.attempts
        for item in receipt_entries + trace_entries
        if item.kind is PaidOperationKind.SEARCH
    )
    checkpoint_entries: tuple[InvestigationCostLedgerEntry, ...] = ()
    missing_search_calls = max(0, checkpoint_search_calls - recorded_search_calls)
    if missing_search_calls:
        checkpoint_entries = (
            InvestigationCostLedgerEntry(
                entry_key=f"checkpoint-search:{investigation_id}",
                source=CostLedgerSource.RESEARCH_CHECKPOINT,
                kind=PaidOperationKind.SEARCH,
                provider=retrieval_provider,
                task="multi-agent research search",
                status="completed",
                attempts=missing_search_calls,
                billing_basis=(
                    CostBillingBasis.EXTERNAL_PLAN
                    if search_uses_external_plan
                    else CostBillingBasis.NOT_METERED
                ),
                note=(
                    "Provider calls are billed outside this API by an external plan."
                    if search_uses_external_plan
                    else "No per-call API price is configured for this provider."
                ),
            ),
        )
    entries = tuple(
        sorted(
            receipt_entries + trace_entries + checkpoint_entries,
            key=lambda item: (item.occurred_at is None, item.occurred_at, item.entry_key),
        )
    )
    return _summarize(investigation_id, entries)


def _receipt_entry(receipt: PaidOperationReceipt) -> InvestigationCostLedgerEntry:
    basis = {
        PaidUsageDisposition.MEASURED: CostBillingBasis.MEASURED,
        PaidUsageDisposition.UNKNOWN_WITH_UPPER_BOUND: (
            CostBillingBasis.UNKNOWN_WITH_UPPER_BOUND
        ),
        PaidUsageDisposition.NOT_APPLICABLE: CostBillingBasis.NOT_METERED,
        PaidUsageDisposition.LEGACY_UNCLASSIFIED: CostBillingBasis.LEGACY_UNKNOWN,
    }[receipt.usage_disposition]
    measured = (
        receipt.estimated_cost_usd
        if receipt.usage_disposition is PaidUsageDisposition.MEASURED
        else None
    )
    return InvestigationCostLedgerEntry(
        entry_key=receipt.spec.operation_key,
        source=CostLedgerSource.PAID_RECEIPT,
        kind=receipt.spec.kind,
        provider=receipt.spec.provider,
        task=receipt.spec.task,
        status=receipt.status.value,
        attempts=receipt.attempt_number,
        input_tokens=receipt.input_tokens,
        cached_input_tokens=receipt.cached_input_tokens,
        output_tokens=receipt.output_tokens,
        measured_cost_usd=measured,
        cost_upper_bound_usd=receipt.estimated_cost_upper_bound_usd,
        duration_seconds=receipt.duration_seconds,
        billing_basis=basis,
        occurred_at=receipt.provider_started_at or receipt.created_at,
        note=receipt.usage_note,
    )


def _trace_entries(
    events: tuple[TraceEvent, ...],
    *,
    receipt_keys: set[str],
) -> tuple[InvestigationCostLedgerEntry, ...]:
    entries: list[dict[str, object]] = []
    pending: dict[str, list[int]] = defaultdict(list)
    for event in sorted(events, key=lambda item: (item.occurred_at, str(item.event_id))):
        paid_key = event.details.get("paid_operation_key")
        if isinstance(paid_key, str) and paid_key in receipt_keys:
            continue
        if event.event_type is TraceEventType.PROVIDER_CALLED:
            task = event.details.get("task")
            research_path = event.details.get("research_path")
            if not isinstance(task, str) and not isinstance(research_path, str):
                continue
            kind = PaidOperationKind.MODEL if isinstance(task, str) else PaidOperationKind.SEARCH
            task_name = task if isinstance(task, str) else f"search:{research_path}"
            provider = str(event.details.get("provider_id") or "unknown-provider")
            external_plan_search = (
                kind is PaidOperationKind.SEARCH
                and provider.casefold().startswith("serpapi")
            )
            entries.append(
                {
                    "entry_key": f"trace:{event.event_id}",
                    "source": CostLedgerSource.INVESTIGATION_TRACE,
                    "kind": kind,
                    "provider": provider,
                    "task": task_name,
                    "status": "called",
                    "attempts": 1,
                    "billing_basis": (
                        CostBillingBasis.LEGACY_UNKNOWN
                        if kind is PaidOperationKind.MODEL
                        else (
                            CostBillingBasis.EXTERNAL_PLAN
                            if external_plan_search
                            else CostBillingBasis.NOT_METERED
                        )
                    ),
                    "occurred_at": event.occurred_at,
                    "note": (
                        "Persisted search call billed outside this API by an external plan."
                        if external_plan_search
                        else "Persisted provider-call trace; usage was not reported."
                    ),
                }
            )
            pending[task_name].append(len(entries) - 1)
            continue
        if event.event_type is TraceEventType.MODEL_USAGE_RECORDED:
            task = event.details.get("task")
            if not isinstance(task, str):
                continue
            candidates = pending.get(task, [])
            index = next(
                (candidate for candidate in candidates if "input_tokens" not in entries[candidate]),
                None,
            )
            if index is None:
                entries.append(
                    {
                        "entry_key": f"trace:{event.event_id}",
                        "source": CostLedgerSource.INVESTIGATION_TRACE,
                        "kind": PaidOperationKind.MODEL,
                        "provider": str(event.details.get("provider_id") or "unknown-provider"),
                        "task": task,
                        "status": "completed" if event.details.get("output_valid") else "failed",
                        "attempts": 1,
                        "occurred_at": event.occurred_at,
                    }
                )
                index = len(entries) - 1
            entry = entries[index]
            input_tokens = _optional_int(event.details.get("input_tokens"))
            cached_tokens = _optional_int(event.details.get("cached_input_tokens"))
            output_tokens = _optional_int(event.details.get("output_tokens"))
            cost = _optional_float(event.details.get("estimated_cost_usd"))
            entry.update(
                {
                    "provider": str(event.details.get("provider_id") or entry["provider"]),
                    "status": "completed" if event.details.get("output_valid") else "failed",
                    "input_tokens": input_tokens,
                    "cached_input_tokens": cached_tokens,
                    "output_tokens": output_tokens,
                    "measured_cost_usd": cost,
                    "duration_seconds": _optional_float(event.details.get("duration_seconds")),
                    "billing_basis": (
                        CostBillingBasis.MEASURED
                        if cost is not None
                        else CostBillingBasis.LEGACY_UNKNOWN
                    ),
                    "note": (
                        "Usage and estimated model price persisted by the provider."
                        if cost is not None
                        else "Provider usage was persisted without a price."
                    ),
                }
            )
            continue
        if event.event_type is TraceEventType.PROVIDER_FAILED:
            task = event.details.get("task")
            if not isinstance(task, str):
                continue
            candidates = pending.get(task, [])
            if candidates:
                entry = entries[candidates[-1]]
                entry["status"] = "failed"
                entry["note"] = (
                    "Provider failure was persisted; any unreported cost remains unknown."
                )
    return tuple(InvestigationCostLedgerEntry.model_validate(item) for item in entries)


def _summarize(
    investigation_id: UUID,
    entries: tuple[InvestigationCostLedgerEntry, ...],
) -> InvestigationCostTelemetryLedger:
    attempted = sum(item.attempts for item in entries)
    failed = sum(
        item.attempts
        for item in entries
        if "failed" in item.status or item.status == PaidReceiptStatus.CANCELLED.value
    )
    ambiguous = sum(
        item.attempts for item in entries if item.status == PaidReceiptStatus.AMBIGUOUS.value
    )
    completed = max(0, attempted - failed - ambiguous)
    unpriced = tuple(
        item
        for item in entries
        if item.billing_basis
        in {
            CostBillingBasis.UNKNOWN_WITH_UPPER_BOUND,
            CostBillingBasis.EXTERNAL_PLAN,
            CostBillingBasis.LEGACY_UNKNOWN,
        }
    )
    bounded = all(item.cost_upper_bound_usd is not None for item in unpriced)
    measured_cost = sum(item.measured_cost_usd or 0 for item in entries)
    upper_bound = (
        measured_cost + sum(item.cost_upper_bound_usd or 0 for item in unpriced)
        if bounded
        else None
    )
    model_calls = sum(
        item.attempts for item in entries if item.kind is PaidOperationKind.MODEL
    )
    search_calls = sum(
        item.attempts for item in entries if item.kind is PaidOperationKind.SEARCH
    )
    external = sum(
        item.attempts
        for item in entries
        if item.billing_basis is CostBillingBasis.EXTERNAL_PLAN
    )
    note = (
        "Measured API cost is exact for priced entries; one or more operations are "
        "unpriced or billed by an external plan, so the displayed total is a lower bound."
        if unpriced
        else (
            "All recorded billable operations have measured prices; external subscription "
            "fees are excluded."
        )
    )
    return InvestigationCostTelemetryLedger(
        investigation_id=investigation_id,
        entries=entries,
        attempted_operations=attempted,
        completed_operations=completed,
        failed_operations=failed,
        ambiguous_operations=ambiguous,
        model_calls=model_calls,
        search_calls=search_calls,
        fetch_calls=sum(
            item.attempts for item in entries if item.kind is PaidOperationKind.FETCH
        ),
        input_tokens=sum(item.input_tokens or 0 for item in entries),
        cached_input_tokens=sum(item.cached_input_tokens or 0 for item in entries),
        output_tokens=sum(item.output_tokens or 0 for item in entries),
        total_tokens=sum(
            (item.input_tokens or 0) + (item.output_tokens or 0) for item in entries
        ),
        measured_cost_usd=measured_cost,
        conservative_cost_upper_bound_usd=upper_bound,
        unpriced_operations=sum(item.attempts for item in unpriced),
        external_plan_operations=external,
        cost_is_lower_bound=bool(unpriced),
        duration_seconds=sum(item.duration_seconds or 0 for item in entries),
        accounting_note=note,
    )


def _optional_int(value: object) -> int | None:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _optional_float(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
