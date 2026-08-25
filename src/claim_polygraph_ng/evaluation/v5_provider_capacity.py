"""One-shot, receipt-protected provider-capacity preflight for V5.4h-a."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from urllib.parse import urlsplit
from uuid import UUID

from claim_polygraph_ng.domain.enums import ResearchPath
from claim_polygraph_ng.domain.investigation import SearchRequest, SearchResult
from claim_polygraph_ng.domain.paid_operations import PaidOperationReceipt, PaidReceiptStatus
from claim_polygraph_ng.persistence.paid_operations import SQLitePaidOperationLedger
from claim_polygraph_ng.providers.base import SearchProvider
from claim_polygraph_ng.providers.idempotent import IdempotentSearchProvider

CANARY_ID = "v5-stage4ha-provider-capacity-canary-v1"
CANARY_INVESTIGATION_ID = UUID("7ecfa769-e230-5c45-a4c5-93cd79232252")
CANARY_CLAIM_ID = UUID("a32245fc-c1de-5256-9d3f-f2f095d3e941")
CANARY_QUERY = 'site:iana.org/help/example-domains "IANA-managed Reserved Domains"'
CANARY_NODE_ID = "v5-stage4ha-provider-capacity-canary"
CANARY_V2_ID = "v5-stage4ha-provider-capacity-canary-v2"
CANARY_V2_INVESTIGATION_ID = UUID("71998264-5775-5831-b1f7-f41da7f2e89e")
CANARY_V2_CLAIM_ID = UUID("5b8b0562-a8bc-5d18-84ad-217fcf7e6fa6")
CANARY_V2_NODE_ID = "v5-stage4ha-provider-capacity-canary-v2"
CANARY_V3_ID = "v5-stage4ha-provider-capacity-canary-v3"
CANARY_V3_INVESTIGATION_ID = UUID("24515c69-f4ce-5d1b-9155-68d570b48ccc")
CANARY_V3_CLAIM_ID = UUID("2a6ea534-6bfc-56e9-b688-6ca7c14d2dc8")
CANARY_V3_NODE_ID = "v5-stage4ha-provider-capacity-canary-v3"


def _safe_results(results: Sequence[SearchResult]) -> tuple[list[dict[str, object]], list[str]]:
    summaries: list[dict[str, object]] = []
    errors: list[str] = []
    for index, result in enumerate(results, start=1):
        url = str(result.url)
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            errors.append(f"result {index} has no valid public HTTP(S) URL")
        if not result.title.strip():
            errors.append(f"result {index} has no title")
        if not (result.snippet or result.inline_content):
            errors.append(f"result {index} has no normalized candidate text")
        provider_id = (
            result.provider_metadata.provider_id if result.provider_metadata is not None else None
        )
        if provider_id is None or not provider_id.startswith("serpapi:"):
            errors.append(f"result {index} lacks SerpAPI provenance metadata")
        summaries.append(
            {
                "rank": index,
                "domain": parsed.hostname,
                "title_sha256": hashlib.sha256(result.title.encode()).hexdigest(),
                "provider_id": provider_id,
            }
        )
    return summaries, errors


def _receipt_summary(receipt: PaidOperationReceipt | None) -> dict[str, object] | None:
    if receipt is None:
        return None
    return {
        "receipt_id": str(receipt.receipt_id),
        "operation_key": receipt.spec.operation_key,
        "status": receipt.status.value,
        "attempt_number": receipt.attempt_number,
        "provider": receipt.spec.provider,
        "engine": receipt.spec.model_or_engine,
        "usage_disposition": receipt.usage_disposition.value,
        "estimated_cost_usd": receipt.estimated_cost_usd,
        "estimated_cost_upper_bound_usd": receipt.estimated_cost_upper_bound_usd,
        "safe_error": receipt.safe_error,
        "result_sha256": receipt.result_sha256,
    }


async def execute_provider_capacity_canary(
    *,
    provider: SearchProvider,
    ledger: SQLitePaidOperationLedger,
    engine: str = "google",
    canary_id: str = CANARY_ID,
    investigation_id: UUID = CANARY_INVESTIGATION_ID,
    claim_id: UUID = CANARY_CLAIM_ID,
    node_id: str = CANARY_NODE_ID,
    authorization_basis: str = "initial V5.4h-a capacity preflight",
    stage: str = "V5.4h-a",
    purpose: str = "receipt-protected SerpAPI provider-capacity preflight",
    worker_id: str = "v5-stage4ha-canary-worker",
) -> dict[str, object]:
    """Execute no more than one provider attempt for this immutable canary identity."""
    request = SearchRequest(
        claim_id=claim_id,
        query=CANARY_QUERY,
        research_path=ResearchPath.GENERAL,
        maximum_results=3,
    )
    guarded = IdempotentSearchProvider(
        provider=provider,
        ledger=ledger,
        investigation_id=investigation_id,
        node_id=node_id,
        worker_id=worker_id,
        engine=engine,
    )
    spec = guarded.operation_spec(request)
    existing = ledger.get(spec.operation_key)
    provider_called = False
    reused_existing_receipt = existing is not None
    results: tuple[SearchResult, ...] = ()
    execution_error: str | None = None

    if existing is not None:
        if existing.status is PaidReceiptStatus.COMPLETED:
            try:
                payload = json.loads(ledger.load_result(existing))
                results = tuple(SearchResult.model_validate(item) for item in payload)
            except Exception as error:  # fail closed on corrupted receipt results
                execution_error = f"{type(error).__name__}: {error}"
        else:
            execution_error = existing.safe_error or (
                "Existing immutable canary receipt is "
                f"{existing.status.value}; retry is prohibited."
            )
    else:
        provider_called = True
        try:
            results = await guarded.search(request)
        except Exception as error:
            execution_error = f"{type(error).__name__}: {error}"

    receipt = ledger.get(spec.operation_key)
    summaries, validation_errors = _safe_results(results)
    if not results:
        validation_errors.append("SerpAPI returned no normalized organic results")
    if receipt is None or receipt.status is not PaidReceiptStatus.COMPLETED:
        validation_errors.append("capacity canary receipt is not completed")
    if receipt is not None and receipt.attempt_number != 1:
        validation_errors.append("capacity canary did not preserve its one-attempt boundary")
    if execution_error:
        validation_errors.append(execution_error)

    capacity_ready = not validation_errors
    return {
        "canary_id": canary_id,
        "stage": stage,
        "purpose": purpose,
        "authorization_basis": authorization_basis,
        "dataset_role": "non_benchmark_synthetic_canary",
        "benchmark_case_used": False,
        "calibration_or_held_out_data_opened": False,
        "query_sha256": hashlib.sha256(CANARY_QUERY.encode()).hexdigest(),
        "provider": provider.provider_id,
        "engine": engine,
        "provider_called_this_run": provider_called,
        "reused_existing_receipt": reused_existing_receipt,
        "retry_permitted": False,
        "maximum_provider_attempts": 1,
        "result_count": len(results),
        "result_summaries": summaries,
        "receipt": _receipt_summary(receipt),
        "capacity_ready": capacity_ready,
        "authorization_request_permitted": capacity_ready,
        "complete_development_replay_authorized": False,
        "validation_errors": validation_errors,
    }
