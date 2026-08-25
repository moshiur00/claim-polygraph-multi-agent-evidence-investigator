from uuid import uuid4

from claim_polygraph_ng.application.cost_ledger import build_investigation_cost_ledger
from claim_polygraph_ng.domain.investigation import (
    InvestigationStage,
    ModelTask,
    TraceEvent,
    TraceEventType,
)


def _event(investigation_id, event_type, details):
    return TraceEvent(
        investigation_id=investigation_id,
        event_type=event_type,
        stage=InvestigationStage.CLAIM_ANALYSIS,
        message="Persisted accounting event.",
        details=details,
    )


def test_canonical_ledger_pairs_provider_call_with_measured_usage() -> None:
    investigation_id = uuid4()
    events = (
        _event(
            investigation_id,
            TraceEventType.PROVIDER_CALLED,
            {
                "provider_id": "openai:gpt-4o-mini",
                "task": ModelTask.NORMALIZE_CLAIM.value,
                "call_number": 1,
            },
        ),
        _event(
            investigation_id,
            TraceEventType.MODEL_USAGE_RECORDED,
            {
                "provider_id": "openai:gpt-4o-mini",
                "model": "gpt-4o-mini",
                "task": ModelTask.NORMALIZE_CLAIM.value,
                "duration_seconds": 0.25,
                "input_tokens": 100,
                "cached_input_tokens": 20,
                "output_tokens": 30,
                "estimated_cost_usd": 0.001,
                "pricing_version": "fixture-v1",
                "output_valid": True,
            },
        ),
    )

    ledger = build_investigation_cost_ledger(
        investigation_id=investigation_id,
        events=events,
    )

    assert len(ledger.entries) == 1
    assert ledger.model_calls == 1
    assert ledger.total_tokens == 130
    assert ledger.measured_cost_usd == 0.001
    assert ledger.cost_is_lower_bound is False
    assert ledger.conservative_cost_upper_bound_usd == 0.001


def test_external_plan_search_is_not_misreported_as_zero_cost() -> None:
    investigation_id = uuid4()

    ledger = build_investigation_cost_ledger(
        investigation_id=investigation_id,
        events=(),
        checkpoint_search_calls=3,
        retrieval_provider="serpapi:google",
        search_uses_external_plan=True,
    )

    assert ledger.search_calls == 3
    assert ledger.external_plan_operations == 3
    assert ledger.unpriced_operations == 3
    assert ledger.cost_is_lower_bound is True
    assert ledger.measured_cost_usd == 0
    assert ledger.conservative_cost_upper_bound_usd is None


def test_traced_serpapi_search_is_classified_as_external_plan() -> None:
    investigation_id = uuid4()
    events = (
        _event(
            investigation_id,
            TraceEventType.PROVIDER_CALLED,
            {
                "provider_id": "serpapi:google",
                "research_path": "primary",
            },
        ),
    )

    ledger = build_investigation_cost_ledger(
        investigation_id=investigation_id,
        events=events,
    )

    assert ledger.search_calls == 1
    assert ledger.external_plan_operations == 1
    assert ledger.unpriced_operations == 1
    assert ledger.cost_is_lower_bound is True


def test_failed_call_without_usage_remains_explicitly_unpriced() -> None:
    investigation_id = uuid4()
    events = (
        _event(
            investigation_id,
            TraceEventType.PROVIDER_CALLED,
            {
                "provider_id": "openai:gpt-4o-mini",
                "task": ModelTask.JUDGE_EVIDENCE.value,
                "call_number": 1,
            },
        ),
        _event(
            investigation_id,
            TraceEventType.PROVIDER_FAILED,
            {
                "provider_id": "openai:gpt-4o-mini",
                "task": ModelTask.JUDGE_EVIDENCE.value,
                "error_type": "ModelUnavailableError",
            },
        ),
    )

    ledger = build_investigation_cost_ledger(
        investigation_id=investigation_id,
        events=events,
    )

    assert ledger.failed_operations == 1
    assert ledger.unpriced_operations == 1
    assert ledger.cost_is_lower_bound is True
    assert ledger.entries[0].status == "failed"
