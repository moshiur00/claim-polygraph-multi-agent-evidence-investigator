"""Stage 9.4 authoritative LangGraph skeleton integration tests."""

import asyncio
import hashlib
from itertools import pairwise

from claim_polygraph_ng.application import InvestigationService
from claim_polygraph_ng.application.langgraph_authoritative import (
    AuthoritativeFixtureLangGraphWorkflow,
)
from claim_polygraph_ng.domain import ArtifactType, ReviewRoutingDecision, ReviewTrigger
from claim_polygraph_ng.domain.authoritative_graph import AuthoritativeGraphPhase
from claim_polygraph_ng.domain.operations import AuthoritativeOperation
from claim_polygraph_ng.domain.paid_operations import PaidOperationKind, PaidOperationSpec
from claim_polygraph_ng.persistence import SQLiteInvestigationRepository
from claim_polygraph_ng.persistence.authoritative_graph import (
    SQLiteAuthoritativeGraphCheckpointRepository,
)
from claim_polygraph_ng.persistence.paid_operations import SQLitePaidOperationLedger
from claim_polygraph_ng.providers import (
    DeterministicModelProvider,
    DeterministicSearchProvider,
)


def test_fixture_graph_calls_all_operations_and_checkpoints_each_one(tmp_path) -> None:
    investigations = SQLiteInvestigationRepository(tmp_path / "investigations.db")
    service = InvestigationService(
        repository=investigations,
        model_provider=DeterministicModelProvider(),
        search_provider=DeterministicSearchProvider(),
    )
    state_path = tmp_path / "authoritative-state.db"
    with AuthoritativeFixtureLangGraphWorkflow(
        service=service,
        investigations=investigations,
        langgraph_checkpoint_path=tmp_path / "langgraph.db",
        state_checkpoint_path=state_path,
    ) as workflow:
        result = asyncio.run(
            workflow.run_to_completion("The fixture programme reduced waste.")
        )

    assert result.state.phase is AuthoritativeGraphPhase.COMPLETE
    assert set(result.state.completed_operations) == set(AuthoritativeOperation)
    assert len(result.state.completed_operations) == len(AuthoritativeOperation)
    assert result.state.final_report_ref is not None
    assert result.report.investigation.status.value == "completed"
    assert result.report.verdict == investigations.list_artifacts(
        result.state.investigation_id,
        result.state.enforced_verdict_ref.artifact_type,
        type(result.report.verdict),
    )[0]
    history = SQLiteAuthoritativeGraphCheckpointRepository(state_path).history(
        result.state.thread_id
    )
    assert len(history) == 18
    assert tuple(item.checkpoint_sequence for item in history) == tuple(range(18))
    assert all(
        set(previous.completed_operations) <= set(current.completed_operations)
        for previous, current in pairwise(history)
    )


def test_new_threads_open_distinct_runtime_budget_scopes(tmp_path) -> None:
    class CountingService(InvestigationService):
        scope_count = 0

        def begin_investigation_execution(self) -> None:
            self.scope_count += 1
            super().begin_investigation_execution()

    investigations = SQLiteInvestigationRepository(tmp_path / "budget-investigations.db")
    service = CountingService(
        repository=investigations,
        model_provider=DeterministicModelProvider(),
        search_provider=DeterministicSearchProvider(),
    )
    with AuthoritativeFixtureLangGraphWorkflow(
        service=service,
        investigations=investigations,
        langgraph_checkpoint_path=tmp_path / "budget-langgraph.db",
        state_checkpoint_path=tmp_path / "budget-state.db",
    ) as workflow:
        asyncio.run(workflow.start("First independent budget scope.", thread_id="first"))
        asyncio.run(workflow.start("Second independent budget scope.", thread_id="second"))
        asyncio.run(workflow.start("Second independent budget scope.", thread_id="second"))

    assert service.scope_count == 2


def test_receipt_identities_are_refreshed_into_durable_graph_state(tmp_path) -> None:
    investigations = SQLiteInvestigationRepository(tmp_path / "receipt-investigations.db")
    receipts = SQLitePaidOperationLedger(tmp_path / "paid-operations.db")
    service = InvestigationService(
        repository=investigations,
        model_provider=DeterministicModelProvider(),
        search_provider=DeterministicSearchProvider(),
        paid_operation_ledger=receipts,
        receipt_guard_model=True,
        receipt_guard_search=True,
    )
    state_path = tmp_path / "receipt-state.db"
    with AuthoritativeFixtureLangGraphWorkflow(
        service=service,
        investigations=investigations,
        langgraph_checkpoint_path=tmp_path / "receipt-langgraph.db",
        state_checkpoint_path=state_path,
    ) as workflow:
        result = asyncio.run(workflow.run_to_completion("A receipt checkpoint claim."))

    stored = receipts.list_receipts(result.state.investigation_id)
    history = SQLiteAuthoritativeGraphCheckpointRepository(state_path).history(
        result.state.thread_id
    )

    assert stored
    assert {item.receipt_id for item in result.state.paid_receipts} == {
        item.receipt_id for item in stored
    }
    assert history[-1].paid_receipts == result.state.paid_receipts


def test_failure_receipt_reconciliation_is_durable_and_idempotent(tmp_path) -> None:
    investigations = SQLiteInvestigationRepository(tmp_path / "failure-receipt-investigations.db")
    receipts = SQLitePaidOperationLedger(tmp_path / "failure-paid-operations.db")
    service = InvestigationService(
        repository=investigations,
        model_provider=DeterministicModelProvider(),
        search_provider=DeterministicSearchProvider(),
        paid_operation_ledger=receipts,
    )
    state_path = tmp_path / "failure-receipt-state.db"
    workflow = AuthoritativeFixtureLangGraphWorkflow(
        service=service,
        investigations=investigations,
        langgraph_checkpoint_path=tmp_path / "failure-receipt-langgraph.db",
        state_checkpoint_path=state_path,
    )
    investigation = service.create_investigation("Receipt reconstruction fixture.")
    initial = workflow._state_repository.latest("receipt-reconstruction")
    assert initial is None
    from claim_polygraph_ng.domain.authoritative_graph import (
        AuthoritativeInvestigationGraphState,
    )

    original = AuthoritativeInvestigationGraphState(
        thread_id="receipt-reconstruction",
        investigation_id=investigation.investigation_id,
    )
    workflow._state_repository.append(original)
    spec = PaidOperationSpec(
        operation_key="v5-stage4u-receipt-reconstruction",
        investigation_id=investigation.investigation_id,
        node_id="execute_research:primary_source",
        kind=PaidOperationKind.SEARCH,
        provider="offline-fixture-search",
        task="offline receipt reconstruction",
        canonical_input_sha256=hashlib.sha256(b"offline fixture").hexdigest(),
    )
    claim = receipts.reserve(spec, worker_id="offline-worker")

    first = workflow._reconcile_paid_receipts("receipt-reconstruction")
    second = workflow._reconcile_paid_receipts("receipt-reconstruction")
    adopted = workflow._latest_checkpoint_base(
        {"authoritative_state": original.model_dump(mode="json")}
    )
    recovered = SQLiteAuthoritativeGraphCheckpointRepository(state_path).latest(
        "receipt-reconstruction"
    )
    history = SQLiteAuthoritativeGraphCheckpointRepository(state_path).history(
        "receipt-reconstruction"
    )

    assert first is not None and recovered is not None
    assert first.paid_receipts[0].receipt_id == claim.receipt.receipt_id
    assert recovered.paid_receipts == first.paid_receipts
    assert second == first
    assert adopted == first
    assert len(history) == 2


def test_fixture_graph_is_zero_cost_and_uses_real_review_interrupt(tmp_path) -> None:
    class ReviewRoutedService(InvestigationService):
        @staticmethod
        def route_review(verdict, readiness, assurance):
            return True

    investigations = SQLiteInvestigationRepository(tmp_path / "review-investigations.db")
    service = ReviewRoutedService(
        repository=investigations,
        model_provider=DeterministicModelProvider(),
        search_provider=DeterministicSearchProvider(),
    )
    with AuthoritativeFixtureLangGraphWorkflow(
        service=service,
        investigations=investigations,
        langgraph_checkpoint_path=tmp_path / "review-langgraph.db",
        state_checkpoint_path=tmp_path / "review-state.db",
    ) as workflow:
        result = asyncio.run(workflow.run_to_completion("A review-routed fixture claim."))

    assert result.state.review_decision_ids
    assert result.state.consumption.model_calls == 0
    assert result.state.consumption.search_calls == 0
    assert result.state.consumption.estimated_cost_usd == 0


def test_submission_review_policy_is_typed_persisted_and_selective(tmp_path) -> None:
    investigations = SQLiteInvestigationRepository(tmp_path / "policy-investigations.db")
    service = InvestigationService(
        repository=investigations,
        model_provider=DeterministicModelProvider(),
        search_provider=DeterministicSearchProvider(),
    )
    with AuthoritativeFixtureLangGraphWorkflow(
        service=service,
        investigations=investigations,
        langgraph_checkpoint_path=tmp_path / "policy-langgraph.db",
        state_checkpoint_path=tmp_path / "policy-state.db",
        require_human_review=True,
    ) as workflow:
        pending = asyncio.run(workflow.start("A submission requesting human review."))

    assert pending.interrupt is not None
    decisions = investigations.list_artifacts(
        pending.state.investigation_id,
        ArtifactType.REVIEW_ROUTING,
        ReviewRoutingDecision,
    )
    assert len(decisions) == 1
    assert decisions[0].review_required
    assert ReviewTrigger.VERDICT_REQUESTED_REVIEW in decisions[0].triggers
