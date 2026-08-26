"""Stage 9.10 single-job authoritative API and SSE integration."""

from time import sleep

from fastapi.testclient import TestClient

from claim_polygraph_ng.api import ApiDependencies, create_app
from claim_polygraph_ng.application.investigation_service import InvestigationService
from claim_polygraph_ng.application.langgraph_authoritative import (
    AuthoritativeFixtureLangGraphWorkflow,
)
from claim_polygraph_ng.domain.api import BoundedOperationBudgetContract
from claim_polygraph_ng.domain.graph import ReviewInterruptPayload
from claim_polygraph_ng.domain.jobs import JobAdmissionPolicy, JobSpec
from claim_polygraph_ng.domain.models import VerdictLabel
from claim_polygraph_ng.persistence import (
    SQLiteInvestigationRepository,
    SQLiteReviewLedger,
)
from claim_polygraph_ng.persistence.jobs import SQLiteJobQueue
from claim_polygraph_ng.providers import (
    DeterministicModelProvider,
    DeterministicSearchProvider,
)


def test_review_interrupt_accepts_full_authoritative_review_reason():
    payload = ReviewInterruptPayload(
        thread_id="thread",
        question="Should this investigation be approved?",
        claim_text="A sufficiently detailed factual claim.",
        provisional_verdict=VerdictLabel.UNSUPPORTED,
        route_reason="r" * 2_000,
    )

    assert len(payload.route_reason) == 2_000


def test_authoritative_job_exposes_checkpoint_sse_and_same_thread_review(tmp_path):
    investigations = SQLiteInvestigationRepository(tmp_path / "investigations.db")
    reviews = SQLiteReviewLedger(tmp_path / "reviews.db")
    service = InvestigationService(
        repository=investigations,
        model_provider=DeterministicModelProvider(),
        search_provider=DeterministicSearchProvider(),
    )
    workflow = AuthoritativeFixtureLangGraphWorkflow(
        service=service,
        investigations=investigations,
        langgraph_checkpoint_path=tmp_path / "langgraph.db",
        state_checkpoint_path=tmp_path / "state.db",
        review_ledger=reviews,
    )
    queue = SQLiteJobQueue(tmp_path / "jobs.db", JobAdmissionPolicy())
    operation_budget = BoundedOperationBudgetContract(
        contract_id="integration-plan-v1",
        plan_sha256="b" * 64,
        maximum_search_calls=4,
        maximum_model_calls=4,
        maximum_fetch_calls=4,
        maximum_provider_operations=12,
        maximum_runtime_seconds=900,
        maximum_cost_usd=0.05,
    )
    app = create_app(
        ApiDependencies(
            investigations=investigations,
            reviews=reviews,
            graph_checkpoint_path=tmp_path / "legacy-graph.db",
            investigate=service.investigate,
            job_queue=queue,
            authoritative_workflow=workflow,
            operation_budget=operation_budget,
        )
    )

    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["operation_budget"] == operation_budget.model_dump(mode="json")

        created = client.post(
            "/api/authoritative-jobs",
            json={"claim": "The fixture claim is true.", "idempotency_key": "stage9.10"},
        )
        assert created.status_code == 202
        assert created.json()["operation_budget"] == operation_budget.model_dump(mode="json")
        assert created.json()["job"]["spec"]["payload"][
            "operation_budget"
        ] == operation_budget.model_dump(mode="json")
        job_id = created.json()["job"]["job_id"]
        thread_id = created.json()["thread_id"]

        current = created.json()
        for _ in range(200):
            current = client.get(f"/api/authoritative-jobs/{job_id}").json()
            if current["job"]["status"] in {"interrupted", "completed", "failed"}:
                break
            sleep(0.02)

        assert current["thread_id"] == thread_id
        assert current["graph"]["checkpoint_sequence"] > 0
        assert current["investigation_id"]
        assert current["publication_status"] in {
            "review_required",
            "published",
            "blocked",
        }
        reconstructed = client.get(
            f"/api/investigations/{current['investigation_id']}/authoritative-job"
        )
        assert reconstructed.status_code == 200
        assert reconstructed.json()["job"]["job_id"] == job_id
        assert reconstructed.json()["thread_id"] == thread_id
        assert (
            reconstructed.json()["graph"]["checkpoint_sequence"]
            == current["graph"]["checkpoint_sequence"]
        )
        if current["job"]["status"] == "interrupted":
            assert current["report_available"] is True
            investigation_id = current["investigation_id"]
            provisional = client.get(f"/api/investigations/{investigation_id}/report")
            assert provisional.status_code == 200
            assert provisional.json()["verdict"]["human_review_required"] is True
            draft = client.get(
                f"/api/investigations/{investigation_id}/report",
                params={"format": "provisional_markdown"},
            )
            assert draft.status_code == 200
            assert "PROVISIONAL — HUMAN REVIEW REQUIRED" in draft.text

        with client.stream(
            "GET",
            f"/api/authoritative-jobs/{job_id}/events?follow=false",
        ) as response:
            body = "".join(response.iter_text())
        assert response.status_code == 200
        assert "event: authoritative_checkpoint" in body
        assert "event: authoritative_state" in body

        checkpoint = current["graph"]["checkpoint_sequence"] + 1
        with client.stream(
            "GET",
            f"/api/authoritative-jobs/{job_id}/events?follow=false",
            headers={"Last-Event-ID": str(checkpoint)},
        ) as response:
            resumed_body = "".join(response.iter_text())
        assert response.status_code == 200
        assert "event: authoritative_state" in resumed_body
        assert "event: authoritative_checkpoint" not in resumed_body

        if current["job"]["status"] == "interrupted":
            resumed = client.post(
                f"/api/authoritative-jobs/{job_id}/review",
                headers={"X-Reviewer-Identity": "Stage Reviewer"},
                json={
                    "decision": {
                        "kind": "approve",
                        "reviewer_identity": "Stage Reviewer",
                        "rationale": "The evidence packet and safeguards were reviewed.",
                    },
                    "approver_identity": "Distinct Stage Approver",
                },
            )
            assert resumed.status_code == 200
            payload = resumed.json()
            assert payload["job"]["status"] == "completed"
            assert payload["thread_id"] == thread_id
            assert payload["graph"]["phase"] == "complete"
            assert payload["review"]["chain_valid"] is True
            investigation = client.get(f"/api/investigations/{payload['investigation_id']}").json()
            assert investigation["status"] == "completed"
            assert investigation["stage"] == "complete"


def test_legacy_read_routes_remain_available_with_authoritative_api(tmp_path):
    investigations = SQLiteInvestigationRepository(tmp_path / "investigations.db")
    reviews = SQLiteReviewLedger(tmp_path / "reviews.db")
    app = create_app(
        ApiDependencies(
            investigations=investigations,
            reviews=reviews,
            graph_checkpoint_path=tmp_path / "legacy-graph.db",
        )
    )
    with TestClient(app) as client:
        assert client.get("/api/investigations").status_code == 200
        assert client.get("/api/reviews").status_code == 200
        assert client.post("/api/investigations", json={"claim": "A claim"}).status_code == 503


def test_restart_refuses_job_with_a_different_operation_budget(tmp_path):
    investigations = SQLiteInvestigationRepository(tmp_path / "investigations.db")
    reviews = SQLiteReviewLedger(tmp_path / "reviews.db")
    service = InvestigationService(
        repository=investigations,
        model_provider=DeterministicModelProvider(),
        search_provider=DeterministicSearchProvider(),
    )
    workflow = AuthoritativeFixtureLangGraphWorkflow(
        service=service,
        investigations=investigations,
        langgraph_checkpoint_path=tmp_path / "langgraph.db",
        state_checkpoint_path=tmp_path / "state.db",
        review_ledger=reviews,
    )
    queue = SQLiteJobQueue(tmp_path / "jobs.db", JobAdmissionPolicy())
    queue.initialize()
    old_budget = BoundedOperationBudgetContract(
        contract_id="old-plan-v1",
        plan_sha256="c" * 64,
        maximum_search_calls=4,
        maximum_model_calls=4,
        maximum_fetch_calls=4,
        maximum_provider_operations=12,
        maximum_runtime_seconds=900,
        maximum_cost_usd=0.05,
    )
    new_budget = old_budget.model_copy(
        update={"contract_id": "new-plan-v1", "plan_sha256": "d" * 64}
    )
    queued = queue.enqueue(
        JobSpec(
            idempotency_key="budget-restart-mismatch",
            kind="authoritative_langgraph_investigation",
            payload={
                "claim": "A bounded replay claim.",
                "thread_id": "bounded-restart-thread",
                "operation_budget": old_budget.model_dump(mode="json"),
            },
            provider="deterministic",
        )
    ).job
    app = create_app(
        ApiDependencies(
            investigations=investigations,
            reviews=reviews,
            graph_checkpoint_path=tmp_path / "legacy-graph.db",
            investigate=service.investigate,
            job_queue=queue,
            authoritative_workflow=workflow,
            operation_budget=new_budget,
        )
    )

    with TestClient(app) as client:
        current = client.get(f"/api/authoritative-jobs/{queued.job_id}").json()
        for _ in range(100):
            if current["job"]["status"] == "failed":
                break
            sleep(0.02)
            current = client.get(f"/api/authoritative-jobs/{queued.job_id}").json()

    assert current["job"]["status"] == "failed"
    assert "operation budget does not match" in current["job"]["last_error"]
    assert investigations.list_investigations() == ()
