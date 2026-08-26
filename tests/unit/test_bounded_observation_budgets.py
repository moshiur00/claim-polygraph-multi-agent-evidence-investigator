from __future__ import annotations

import pytest

from claim_polygraph_ng.api_server import (
    _bounded_observation_budgets,
    _bounded_observation_configuration,
)

OBSERVATION_ENV = (
    "CLAIM_POLYGRAPH_BOUNDED_OBSERVATION",
    "CLAIM_POLYGRAPH_OPERATION_BUDGET_MODE",
    "CLAIM_POLYGRAPH_OBSERVATION_CONTRACT_ID",
    "CLAIM_POLYGRAPH_OBSERVATION_PLAN_SHA256",
    "CLAIM_POLYGRAPH_OBSERVATION_MAX_SEARCH_CALLS",
    "CLAIM_POLYGRAPH_OBSERVATION_MAX_MODEL_CALLS",
    "CLAIM_POLYGRAPH_OBSERVATION_MAX_FETCH_CALLS",
    "CLAIM_POLYGRAPH_OBSERVATION_MAX_PROVIDER_OPERATIONS",
    "CLAIM_POLYGRAPH_OBSERVATION_MAX_RUNTIME_SECONDS",
    "CLAIM_POLYGRAPH_OBSERVATION_MAX_COST_USD",
)


def _clear(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in OBSERVATION_ENV:
        monkeypatch.delenv(name, raising=False)


def _bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("CLAIM_POLYGRAPH_OPERATION_BUDGET_MODE", "bounded_replay")
    monkeypatch.setenv("CLAIM_POLYGRAPH_OBSERVATION_CONTRACT_ID", "frozen-plan-v1")
    monkeypatch.setenv("CLAIM_POLYGRAPH_OBSERVATION_PLAN_SHA256", "a" * 64)
    monkeypatch.setenv("CLAIM_POLYGRAPH_OBSERVATION_MAX_SEARCH_CALLS", "4")
    monkeypatch.setenv("CLAIM_POLYGRAPH_OBSERVATION_MAX_MODEL_CALLS", "4")
    monkeypatch.setenv("CLAIM_POLYGRAPH_OBSERVATION_MAX_FETCH_CALLS", "4")
    monkeypatch.setenv("CLAIM_POLYGRAPH_OBSERVATION_MAX_PROVIDER_OPERATIONS", "12")
    monkeypatch.setenv("CLAIM_POLYGRAPH_OBSERVATION_MAX_RUNTIME_SECONDS", "900")
    monkeypatch.setenv("CLAIM_POLYGRAPH_OBSERVATION_MAX_COST_USD", "0.05")


def test_bounded_observation_is_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear(monkeypatch)

    assert _bounded_observation_budgets() == (None, None)


def test_bounded_observation_applies_identical_provider_ceilings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _bounded(monkeypatch)

    runtime, research, contract = _bounded_observation_configuration()

    assert runtime is not None
    assert research is not None
    assert runtime.budget.maximum_search_calls == 4
    assert runtime.budget.maximum_llm_calls == 4
    assert runtime.budget.maximum_pages_fetched == 4
    assert runtime.budget.maximum_cost_usd == 0.05
    assert research.maximum_search_calls == 4
    assert research.maximum_model_calls == 4
    assert research.maximum_pages_per_component == 4
    assert research.maximum_cost_usd == 0.05
    assert contract is not None
    assert contract.contract_id == "frozen-plan-v1"
    assert contract.plan_sha256 == "a" * 64
    assert contract.maximum_provider_operations == 12


def test_bounded_observation_requires_complete_explicit_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _bounded(monkeypatch)
    monkeypatch.delenv("CLAIM_POLYGRAPH_OBSERVATION_MAX_SEARCH_CALLS", raising=False)

    with pytest.raises(ValueError, match="configuration is incomplete"):
        _bounded_observation_budgets()


def test_observation_variables_without_explicit_mode_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("CLAIM_POLYGRAPH_OBSERVATION_MAX_SEARCH_CALLS", "4")

    with pytest.raises(ValueError, match="OPERATION_BUDGET_MODE=bounded_replay"):
        _bounded_observation_configuration()


def test_legacy_boolean_cannot_silently_enable_a_replay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("CLAIM_POLYGRAPH_BOUNDED_OBSERVATION", "true")

    with pytest.raises(ValueError, match="OPERATION_BUDGET_MODE=bounded_replay"):
        _bounded_observation_configuration()


def test_provider_operation_ceiling_cannot_undercut_reserved_operations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _bounded(monkeypatch)
    monkeypatch.setenv("CLAIM_POLYGRAPH_OBSERVATION_MAX_PROVIDER_OPERATIONS", "7")

    with pytest.raises(ValueError, match="below search, model, and fetch"):
        _bounded_observation_configuration()
