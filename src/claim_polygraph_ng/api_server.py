"""Runnable local API with explicit deterministic or live retrieval."""

import os
from pathlib import Path

import uvicorn

from claim_polygraph_ng.api import ApiDependencies, create_app
from claim_polygraph_ng.application import (
    AuthoritativeMultiAgentResearchAdapter,
    AuthoritativeVerificationFanOutWorkflow,
    ClaimExtractionService,
    DeterministicResearchWorker,
    DirectInvestigationOrchestrator,
    ExperimentalMultiAgentInvestigationOrchestrator,
    InvestigationService,
    LangGraphAdversarialArgumentWorkflow,
    LangGraphInvestigationOrchestrator,
    LangGraphResearchFanOutWorkflow,
    MultiAgentInvestigationService,
    SharedResearchOperations,
    load_controlled_candidate_policy,
    parse_orchestrator_mode,
)
from claim_polygraph_ng.application.langgraph_authoritative import (
    AuthoritativeFixtureLangGraphWorkflow,
)
from claim_polygraph_ng.config import (
    CostClass,
    ExecutionBudget,
    OperatingMode,
    RuntimePolicy,
)
from claim_polygraph_ng.domain.api import BoundedOperationBudgetContract
from claim_polygraph_ng.domain.jobs import JobAdmissionPolicy
from claim_polygraph_ng.domain.research import ResearchBudget
from claim_polygraph_ng.domain.telemetry import MetricName
from claim_polygraph_ng.persistence import (
    SQLiteInvestigationRepository,
    SQLiteResearchRepository,
    SQLiteReviewLedger,
)
from claim_polygraph_ng.persistence.jobs import SQLiteJobQueue
from claim_polygraph_ng.persistence.paid_operations import SQLitePaidOperationLedger
from claim_polygraph_ng.providers import (
    DeterministicModelProvider,
    DeterministicSearchProvider,
    OpenAIStructuredModelProvider,
    SearXNGSearchProvider,
    SerpAPISearchProvider,
)
from claim_polygraph_ng.retrieval import FetchedDocument, SafeHttpFetcher, UrlSafetyPolicy
from claim_polygraph_ng.telemetry import TelemetryCollector


class _InlineOnlyFetcher:
    """Fail closed if a deterministic development search result lacks inline text."""

    provider_id = "inline-only"

    async def fetch(self, url: str) -> FetchedDocument:
        raise RuntimeError(f"deterministic development result requires inline content: {url}")


def _configured_search():
    """Select retrieval explicitly; never silently fall back from a live mode."""
    mode = os.getenv("CLAIM_POLYGRAPH_SEARCH_PROVIDER", "deterministic").strip().casefold()
    if mode == "deterministic":
        return DeterministicSearchProvider(), _InlineOnlyFetcher(), False
    if mode == "searxng":
        base_url = os.getenv("SEARXNG_BASE_URL", "http://searxng:8080")
        engines = tuple(
            value.strip() for value in os.getenv("SEARXNG_ENGINES", "").split(",") if value.strip()
        )
        return (
            SearXNGSearchProvider(base_url, engines=engines),
            SafeHttpFetcher(policy=UrlSafetyPolicy()),
            True,
        )
    if mode == "serpapi":
        api_key = os.getenv("SERPAPI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("CLAIM_POLYGRAPH_SEARCH_PROVIDER=serpapi requires SERPAPI_API_KEY")
        return (
            SerpAPISearchProvider(
                api_key=api_key,
                engine=os.getenv("SERPAPI_ENGINE", "google"),
                language=os.getenv("SERPAPI_LANGUAGE", "en"),
                country=os.getenv("SERPAPI_COUNTRY", "us"),
                timeout_seconds=float(os.getenv("SERPAPI_TIMEOUT_SECONDS", "15")),
            ),
            SafeHttpFetcher(policy=UrlSafetyPolicy()),
            True,
        )
    raise RuntimeError("CLAIM_POLYGRAPH_SEARCH_PROVIDER must be deterministic, searxng, or serpapi")


def _configured_model():
    mode = os.getenv("CLAIM_POLYGRAPH_MODEL_PROVIDER", "deterministic").strip().casefold()
    if mode == "deterministic":
        return DeterministicModelProvider()
    if mode == "openai":
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("CLAIM_POLYGRAPH_MODEL_PROVIDER=openai requires OPENAI_API_KEY")
        return OpenAIStructuredModelProvider(
            api_key=api_key,
            model=os.getenv("OPENAI_MODEL", "gpt-5.4-mini"),
            fast_model=os.getenv("OPENAI_FAST_MODEL", "gpt-4o-mini"),
            timeout_seconds=float(os.getenv("OPENAI_TIMEOUT_SECONDS", "60")),
        )
    raise RuntimeError("CLAIM_POLYGRAPH_MODEL_PROVIDER must be deterministic or openai")


def _bounded_observation_configuration() -> tuple[
    RuntimePolicy | None,
    ResearchBudget | None,
    BoundedOperationBudgetContract | None,
]:
    """Load an explicit, fail-closed budget for a dedicated replay process.

    Standard deployments retain the established defaults. A bounded replay must
    explicitly declare its mode, frozen plan identity and every limit. Merely
    supplying one legacy observation variable is rejected so evaluation intent
    cannot silently fall back to the ordinary application budget.
    """
    mode = os.getenv("CLAIM_POLYGRAPH_OPERATION_BUDGET_MODE", "standard").strip().casefold()
    observation_names = (
        "CLAIM_POLYGRAPH_OBSERVATION_CONTRACT_ID",
        "CLAIM_POLYGRAPH_OBSERVATION_PLAN_SHA256",
        "CLAIM_POLYGRAPH_OBSERVATION_MAX_SEARCH_CALLS",
        "CLAIM_POLYGRAPH_OBSERVATION_MAX_MODEL_CALLS",
        "CLAIM_POLYGRAPH_OBSERVATION_MAX_FETCH_CALLS",
        "CLAIM_POLYGRAPH_OBSERVATION_MAX_PROVIDER_OPERATIONS",
        "CLAIM_POLYGRAPH_OBSERVATION_MAX_RUNTIME_SECONDS",
        "CLAIM_POLYGRAPH_OBSERVATION_MAX_COST_USD",
    )
    legacy_enabled = os.getenv(
        "CLAIM_POLYGRAPH_BOUNDED_OBSERVATION", "false"
    ).strip().casefold() in {"1", "true", "yes", "on"}
    if mode == "standard":
        configured = [name for name in observation_names if os.getenv(name)]
        if legacy_enabled or configured:
            raise ValueError(
                "bounded replay variables require "
                "CLAIM_POLYGRAPH_OPERATION_BUDGET_MODE=bounded_replay"
            )
        return None, None, None
    if mode != "bounded_replay":
        raise ValueError("CLAIM_POLYGRAPH_OPERATION_BUDGET_MODE must be standard or bounded_replay")

    missing = [name for name in observation_names if not os.getenv(name)]
    if missing:
        raise ValueError(
            "bounded replay configuration is incomplete; missing: " + ", ".join(missing)
        )

    maximum_search_calls = int(os.environ["CLAIM_POLYGRAPH_OBSERVATION_MAX_SEARCH_CALLS"])
    maximum_model_calls = int(os.environ["CLAIM_POLYGRAPH_OBSERVATION_MAX_MODEL_CALLS"])
    maximum_fetch_calls = int(os.environ["CLAIM_POLYGRAPH_OBSERVATION_MAX_FETCH_CALLS"])
    maximum_provider_operations = int(
        os.environ["CLAIM_POLYGRAPH_OBSERVATION_MAX_PROVIDER_OPERATIONS"]
    )
    maximum_runtime_seconds = int(os.environ["CLAIM_POLYGRAPH_OBSERVATION_MAX_RUNTIME_SECONDS"])
    maximum_cost_usd = float(os.environ["CLAIM_POLYGRAPH_OBSERVATION_MAX_COST_USD"])
    if (
        min(
            maximum_search_calls,
            maximum_model_calls,
            maximum_fetch_calls,
            maximum_provider_operations,
        )
        < 1
    ):
        raise ValueError("bounded observation provider limits must be positive")
    reserved_provider_operations = maximum_search_calls + maximum_model_calls + maximum_fetch_calls
    if maximum_provider_operations < reserved_provider_operations:
        raise ValueError(
            "maximum provider operations cannot be below search, model, and fetch ceilings"
        )
    if maximum_cost_usd <= 0:
        raise ValueError("bounded observation cost limit must be positive")

    runtime = RuntimePolicy(
        operating_mode=OperatingMode.HYBRID,
        allowed_cost_classes=frozenset(
            {CostClass.LOCAL, CostClass.FREE_PUBLIC_API, CostClass.CHEAP_PAID}
        ),
        budget=ExecutionBudget(
            maximum_llm_calls=maximum_model_calls,
            maximum_search_calls=maximum_search_calls,
            maximum_pages_fetched=maximum_fetch_calls,
            maximum_research_rounds=2,
            maximum_runtime_seconds=maximum_runtime_seconds,
            maximum_cost_usd=maximum_cost_usd,
        ),
    )
    research = ResearchBudget(
        maximum_rounds=2,
        maximum_concurrent_roles=3,
        maximum_role_activations_per_component=4,
        maximum_queries_per_role_per_round=2,
        maximum_search_calls=maximum_search_calls,
        maximum_candidates_per_query=10,
        maximum_pages_per_component=maximum_fetch_calls,
        maximum_model_calls=maximum_model_calls,
        maximum_duration_seconds=float(maximum_runtime_seconds),
        maximum_cost_usd=maximum_cost_usd,
    )
    contract = BoundedOperationBudgetContract(
        contract_id=os.environ["CLAIM_POLYGRAPH_OBSERVATION_CONTRACT_ID"],
        plan_sha256=os.environ["CLAIM_POLYGRAPH_OBSERVATION_PLAN_SHA256"].casefold(),
        maximum_search_calls=maximum_search_calls,
        maximum_model_calls=maximum_model_calls,
        maximum_fetch_calls=maximum_fetch_calls,
        maximum_provider_operations=maximum_provider_operations,
        maximum_runtime_seconds=maximum_runtime_seconds,
        maximum_cost_usd=maximum_cost_usd,
    )
    return runtime, research, contract


def _bounded_observation_budgets() -> tuple[RuntimePolicy | None, ResearchBudget | None]:
    """Backward-compatible view used by existing internal callers and tests."""
    runtime, research, _ = _bounded_observation_configuration()
    return runtime, research


def build_development_app(
    data_directory: str | Path = "data",
    *,
    orchestrator: str | None = None,
):
    """Wire the API to deterministic providers and local SQLite databases."""
    root = Path(data_directory)
    root.mkdir(parents=True, exist_ok=True)
    search_provider, content_fetcher, live_research = _configured_search()
    model_provider = _configured_model()
    runtime_policy, research_budget, operation_budget = _bounded_observation_configuration()
    telemetry = TelemetryCollector(root / "telemetry.db")
    repository = SQLiteInvestigationRepository(root / "investigations.db")
    paid_operation_ledger = SQLitePaidOperationLedger(root / "paid-operations.db")
    controlled_candidate_policy = None
    controlled_candidate_enabled = os.getenv(
        "CLAIM_POLYGRAPH_V5_CONTROLLED_CANDIDATE_INTEGRATION", "false"
    ).strip().casefold() in {"1", "true", "yes", "on"}
    if controlled_candidate_enabled:
        controlled_candidate_policy = load_controlled_candidate_policy(
            os.getenv(
                "CLAIM_POLYGRAPH_V5_CONTROLLED_CANDIDATE_GATE_PATH",
                "artifacts/evaluations/v5-stage4p-human-shadow-adjudication-v1.json",
            )
        )
    service = InvestigationService(
        repository=repository,
        model_provider=model_provider,
        search_provider=search_provider,
        content_fetcher=content_fetcher if live_research else None,
        runtime_policy=runtime_policy,
        paid_operation_ledger=paid_operation_ledger,
        receipt_guard_model=model_provider.provider_id.startswith("openai:"),
        receipt_guard_search=search_provider.provider_id.startswith("serpapi:"),
        shadow_reconciliation_enabled=os.getenv("CLAIM_POLYGRAPH_V5_SHADOW_RECONCILIATION", "true")
        .strip()
        .casefold()
        in {"1", "true", "yes", "on"},
        controlled_candidate_policy=controlled_candidate_policy,
    )
    reviews = SQLiteReviewLedger(root / "reviews.db")
    checkpoint_path = root / "langgraph-checkpoints.db"
    job_queue = SQLiteJobQueue(
        root / "jobs.db",
        JobAdmissionPolicy(
            maximum_queue_depth=50,
            maximum_active_jobs=1,
            default_provider_limit=1,
        ),
    )
    research_repository = SQLiteResearchRepository(root / "research.db")
    shared_research = SharedResearchOperations(
        repository=research_repository,
        search_provider=search_provider,
        fetcher=content_fetcher,
        telemetry=telemetry,
        paid_operation_ledger=paid_operation_ledger,
        receipt_guard_search=search_provider.provider_id.startswith("serpapi:"),
    )
    authoritative_workflow = AuthoritativeFixtureLangGraphWorkflow(
        service=service,
        investigations=repository,
        langgraph_checkpoint_path=root / "authoritative-langgraph.db",
        state_checkpoint_path=root / "authoritative-state.db",
        research_adapter=AuthoritativeMultiAgentResearchAdapter(
            workflow=LangGraphResearchFanOutWorkflow(
                repository=research_repository,
                operations=shared_research,
                worker=DeterministicResearchWorker(research_repository),
                telemetry=telemetry,
            ),
            paid_capable=live_research,
            paid_operation_ledger=paid_operation_ledger,
        ),
        research_budget=research_budget,
        verification_workflow=AuthoritativeVerificationFanOutWorkflow(),
        argument_workflow=LangGraphAdversarialArgumentWorkflow(repository=research_repository),
        review_ledger=reviews,
    )

    async def investigate_authoritatively(claim: str):
        try:
            return await service.investigate(claim)
        finally:
            for usage in service.model_usage:
                telemetry.metric(
                    MetricName.MODEL_TOKENS,
                    usage.input_tokens + usage.output_tokens,
                    "tokens",
                    attributes={"provider.id": model_provider.provider_id, "model": usage.model},
                )
                if usage.estimated_cost_usd is not None:
                    telemetry.metric(
                        MetricName.MODEL_COST_USD,
                        usage.estimated_cost_usd,
                        "usd",
                        attributes={
                            "provider.id": model_provider.provider_id,
                            "model": usage.model,
                        },
                    )

    selected = parse_orchestrator_mode(
        orchestrator or os.getenv("CLAIM_POLYGRAPH_ORCHESTRATOR", "langgraph")
    )
    if selected.value == "langgraph":
        selected_orchestrator = LangGraphInvestigationOrchestrator(
            investigate_authoritatively=investigate_authoritatively,
            checkpoint_path=checkpoint_path,
            reviews=reviews,
            argument_workflow=LangGraphAdversarialArgumentWorkflow(
                repository=research_repository,
            ),
            research_fan_out=LangGraphResearchFanOutWorkflow(
                repository=research_repository,
                operations=shared_research,
                worker=DeterministicResearchWorker(research_repository),
                telemetry=telemetry,
            ),
            telemetry=telemetry,
        )
    elif selected.value == "direct":
        selected_orchestrator = DirectInvestigationOrchestrator(investigate_authoritatively)
    else:
        durable_authoritative = LangGraphInvestigationOrchestrator(
            investigate_authoritatively=investigate_authoritatively,
            checkpoint_path=checkpoint_path,
            reviews=reviews,
            telemetry=telemetry,
        )
        selected_orchestrator = ExperimentalMultiAgentInvestigationOrchestrator(
            investigate_authoritatively=durable_authoritative.investigate,
            multi_agent_service=MultiAgentInvestigationService(
                repository=research_repository,
                operations=shared_research,
            ),
        )
    return create_app(
        ApiDependencies(
            investigations=repository,
            reviews=reviews,
            graph_checkpoint_path=checkpoint_path,
            investigate=selected_orchestrator.investigate,
            orchestrator_mode=selected_orchestrator.mode,
            extract_claims=ClaimExtractionService(
                SafeHttpFetcher(policy=UrlSafetyPolicy()).fetch
            ).extract,
            telemetry=telemetry,
            retrieval_provider=search_provider.provider_id,
            live_research=live_research,
            model_provider=model_provider.provider_id,
            job_queue=job_queue,
            authoritative_workflow=authoritative_workflow,
            paid_operation_ledger=paid_operation_ledger,
            operation_budget=operation_budget,
        )
    )


def create_development_app():
    """ASGI factory used by Uvicorn without import-time filesystem writes."""
    return build_development_app(os.getenv("CLAIM_POLYGRAPH_DATA_DIR", "data"))


def main() -> None:
    """Run the local development API; production deployment supplies its own ASGI wiring."""
    uvicorn.run(
        "claim_polygraph_ng.api_server:create_development_app",
        host=os.getenv("CLAIM_POLYGRAPH_API_HOST", "127.0.0.1"),
        port=int(os.getenv("CLAIM_POLYGRAPH_API_PORT", "8000")),
        factory=True,
        reload=False,
    )
