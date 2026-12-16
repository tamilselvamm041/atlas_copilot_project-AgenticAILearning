import os

import pytest
import ticket_rag_langsmith_tracing as tracing
from langchain_core.documents import Document
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.runnables import RunnableLambda
from langsmith import agent_address
from pydantic import SecretStr


def test_configure_langsmith_uses_agent_and_hides_inputs(monkeypatch):
    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    monkeypatch.setattr(tracing, "Client", FakeClient)
    for variable in (
        "LANGSMITH_TRACING",
        "LANGCHAIN_TRACING_V2",
        "LANGSMITH_API_KEY",
        "LANGSMITH_ENDPOINT",
        "LANGSMITH_AGENT_ID",
        "LANGSMITH_AGENT_ENVIRONMENT",
        "LANGSMITH_HIDE_INPUTS",
        "LANGSMITH_HIDE_OUTPUTS",
        "LANGSMITH_WORKSPACE_ID",
        "LANGCHAIN_API_KEY",
        "LANGCHAIN_ENDPOINT",
    ):
        monkeypatch.setenv(variable, "previous-value")
    monkeypatch.setenv("LANGSMITH_PROJECT", "legacy-project")
    monkeypatch.setenv("LANGCHAIN_PROJECT", "legacy-chain-project")
    monkeypatch.setenv("LANGCHAIN_SESSION", "legacy-session")
    settings = tracing.Settings(
        langsmith_api_key=SecretStr("test-only-key"),
        langsmith_endpoint="https://smith.example.test",
        langsmith_agent_id="atlas-copilot",
        langsmith_agent_environment="local",
        langsmith_workspace_id="workspace-test",
    )

    client, destination = tracing.configure_langsmith(settings)

    assert destination == agent_address("atlas-copilot", "local")
    assert client.kwargs["hide_inputs"] is True
    assert client.kwargs["hide_outputs"] is True
    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "false"
    assert os.environ["LANGSMITH_HIDE_INPUTS"] == "true"
    assert os.environ["LANGSMITH_HIDE_OUTPUTS"] == "true"
    assert "LANGSMITH_PROJECT" not in os.environ
    assert "LANGCHAIN_PROJECT" not in os.environ
    assert "LANGCHAIN_SESSION" not in os.environ
    assert "LANGCHAIN_API_KEY" not in os.environ
    assert "LANGCHAIN_ENDPOINT" not in os.environ


def test_account_access_route_uses_generic_answer_without_retrieval():
    class FakeRetriever:
        calls = 0

        def invoke(self, query):
            self.calls += 1
            return []

    class FakeReranker:
        def predict(self, pairs):
            raise AssertionError("Reranking must not run for account-access queries.")

    retriever = FakeRetriever()
    chain = tracing.build_ticket_chain(
        RunnableLambda(lambda _: tracing.TicketIntent(route="account_access")),
        RunnableLambda(lambda _: "Use the official account recovery flow."),
        RunnableLambda(lambda _: "unused"),
        retriever,
        FakeReranker(),
    )

    result = chain.invoke({"query": "I cannot sign in to my account."})

    assert result["route"] == "account_access"
    assert result["answer"] == "Use the official account recovery flow."
    assert result["retrieved_ticket_ids"] == []
    assert result["output_check"]["passed"] is True
    assert retriever.calls == 0


def test_ticket_retrieval_route_reranks_and_checks_citations():
    class FakeRetriever:
        def invoke(self, query):
            assert query == "Why is VPN disconnecting?"
            return [
                Document(
                    page_content="Ticket 1001: VPN disconnects every ten minutes.",
                    metadata={"ticket_id": "1001"},
                )
            ]

    class FakeReranker:
        def predict(self, pairs):
            assert pairs[0][0] == "Why is VPN disconnecting?"
            return [0.9 for _ in pairs]

    chain = tracing.build_ticket_chain(
        RunnableLambda(lambda _: tracing.TicketIntent(route="ticket_retrieval")),
        RunnableLambda(lambda _: "unused"),
        RunnableLambda(
            lambda inputs: (
                "Ticket 1001 reports VPN disconnects every ten minutes. "
                f"Context: {inputs['context']}"
            )
        ),
        FakeRetriever(),
        FakeReranker(),
    )

    result = chain.invoke({"query": "Why is VPN disconnecting?"})

    assert result["route"] == "ticket_retrieval"
    assert result["retrieved_ticket_ids"] == ["1001"]
    assert result["reranker_scores"] == [0.9]
    assert result["output_check"]["passed"] is True
    assert result["output_check"]["cited_ticket_ids"] == ["1001"]


def test_deterministic_check_rejects_uncited_or_unretrieved_ticket_ids():
    result = tracing.deterministic_output_check(
        {
            "route": "ticket_retrieval",
            "answer": "Ticket 9999 reports an outage.",
            "retrieved_ticket_ids": ["1001"],
            "reranker_scores": [0.9],
        }
    )

    assert result["output_check"]["passed"] is False
    assert (
        "The answer cites ticket IDs that were not retrieved."
        in (result["output_check"]["issues"])
    )


def test_cost_estimates_compare_models_and_cached_input():
    expensive = tracing.estimated_cost_usd("gpt-5.1", 1_000, 100)
    cheaper = tracing.estimated_cost_usd("gpt-4o-mini", 1_000, 100)
    cached = tracing.estimated_cost_usd("gpt-4o-mini", 100, 20, 50)

    assert expensive == 0.00225
    assert cheaper == 0.00021
    assert cached == 0.00002325
    assert expensive > cheaper
    assert tracing.estimated_cost_usd("gpt-5.1-mini", 1_000, 100) is None
    assert tracing.total_estimated_cost(
        [{"estimated_cost_usd": 0.1}, {"estimated_cost_usd": 0.2}]
    ) == pytest.approx(0.3)
    assert tracing.total_estimated_cost([{"estimated_cost_usd": None}]) is None


def test_cost_logger_records_llm_callback_with_scenario(tmp_path):
    callback = tracing.CostLoggerCallback(
        model_hint="gpt-4o-mini",
        log_path=tmp_path / "costs.jsonl",
        scenario="gpt-4o-mini",
    )
    FakeListChatModel(responses=["ok"]).invoke(
        "test prompt",
        config={"callbacks": [callback]},
    )

    assert len(callback.records) == 1
    assert callback.records[0]["scenario"] == "gpt-4o-mini"
    assert callback.records[0]["status"] == "success"
    assert callback.records[0]["duration_ms"] is not None


def test_deterministic_check_reports_invalid_result_shape():
    result = tracing.deterministic_output_check(
        {"route": "account_access", "answer": "Try account recovery."}
    )

    assert result["output_check"]["passed"] is False
    assert (
        "The retrieved ticket ID list is invalid." in result["output_check"]["issues"]
    )


def test_account_access_check_rejects_ticket_citations():
    result = tracing.deterministic_output_check(
        {
            "route": "account_access",
            "answer": "Ticket 1001 might help.",
            "retrieved_ticket_ids": [],
        }
    )

    assert result["output_check"]["passed"] is False
    assert (
        "The account-access answer must not use or cite ticket records."
        in result["output_check"]["issues"]
    )


def test_explicit_tracer_balances_nested_runnable_callbacks(monkeypatch):
    class InMemoryClient:
        def __init__(self):
            self.created = 0
            self.updated = 0

        def create_run(self, *args, **kwargs):
            self.created += 1

        def update_run(self, *args, **kwargs):
            self.updated += 1

    class FakeRetriever:
        def invoke(self, query):
            return [
                Document(
                    page_content="Ticket 1001: VPN disconnects.",
                    metadata={"ticket_id": "1001"},
                )
            ]

    class FakeReranker:
        def predict(self, pairs):
            return [0.9 for _ in pairs]

    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    client = InMemoryClient()
    tracer = tracing.build_langsmith_tracer(
        client,
        agent_address("atlas-copilot", "local"),
        "fake-classifier",
        "fake-answer",
    )
    chain = tracing.build_ticket_chain(
        RunnableLambda(lambda _: tracing.TicketIntent(route="ticket_retrieval")),
        RunnableLambda(lambda _: "unused"),
        RunnableLambda(lambda _: "Ticket 1001 is relevant."),
        FakeRetriever(),
        FakeReranker(),
    )

    result = chain.invoke({"query": "VPN?"}, config={"callbacks": [tracer]})

    assert result["answer"] == "Ticket 1001 is relevant."
    assert result["output_check"]["passed"] is True
    assert client.created > 0
    assert client.created == client.updated
