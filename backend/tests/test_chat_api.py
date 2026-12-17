from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import chat_api
from atlas.chat_api import SYSTEM_PROMPT
from atlas.ingest import docs_api


class FakeCompletions:
    def __init__(self) -> None:
        self.request: dict[str, Any] | None = None
        self.stream_chunks: list[SimpleNamespace] = []
        self.stream_error: Exception | None = None
        self.stream_closed = False

    async def create(self, **request: Any) -> Any:
        self.request = request
        if request.get("stream"):
            return FakeStream(self)
        message = SimpleNamespace(content="Try reconnecting to the VPN.")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class FakeStream:
    def __init__(self, completions: FakeCompletions) -> None:
        self.completions = completions

    def __aiter__(self) -> Any:
        async def chunks():
            for chunk in self.completions.stream_chunks:
                yield chunk
            if self.completions.stream_error is not None:
                raise self.completions.stream_error

        return chunks()

    async def close(self) -> None:
        self.completions.stream_closed = True


class FakeProviderError(chat_api.APIError):
    def __init__(self) -> None:
        Exception.__init__(self, "Provider failure for test.")


class FakeClient:
    def __init__(self) -> None:
        self.completions = FakeCompletions()
        self.chat = SimpleNamespace(completions=self.completions)

    async def close(self) -> None:
        pass


def fake_provider(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    monkeypatch.setenv("ATLAS_LLM_API_KEY", "test-key-not-used-for-network")
    fake_client = FakeClient()
    monkeypatch.setattr(chat_api, "AsyncOpenAI", lambda **_: fake_client)
    return fake_client


def test_chat_uses_backend_client_and_returns_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = fake_provider(monkeypatch)
    with TestClient(chat_api.app) as client:
        response = client.post(
            "/api/chat",
            json={
                "messages": [
                    {"role": "user", "content": "My VPN keeps disconnecting."}
                ]
            },
        )

    assert response.status_code == 200
    assert response.json() == {"reply": "Try reconnecting to the VPN."}
    assert fake_client.completions.request is not None
    assert fake_client.completions.request["messages"] == [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "My VPN keeps disconnecting."},
    ]


def test_chat_streams_provider_tokens_and_completes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = fake_provider(monkeypatch)
    fake_client.completions.stream_chunks = [
        SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content="Reconnect "))],
        ),
        SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content="to the VPN."))],
        ),
    ]

    with TestClient(chat_api.app) as client:
        response = client.post(
            "/api/chat/stream",
            json={
                "messages": [
                    {"role": "user", "content": "My VPN keeps disconnecting."},
                ],
            },
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "event: status" in response.text
    assert 'event: token\ndata: {"text": "Reconnect "}' in response.text
    assert 'event: token\ndata: {"text": "to the VPN."}' in response.text
    assert response.text.rstrip().endswith(
        'event: done\ndata: {"message": "Response complete."}'
    )
    assert fake_client.completions.request is not None
    assert fake_client.completions.request["stream"] is True
    assert fake_client.completions.request["messages"] == [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "My VPN keeps disconnecting."},
    ]
    assert fake_client.completions.stream_closed is True


def test_chat_stream_rejects_invalid_conversation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = fake_provider(monkeypatch)

    with TestClient(chat_api.app) as client:
        response = client.post(
            "/api/chat/stream",
            json={"messages": [{"role": "assistant", "content": "Hello"}]},
        )

    assert response.status_code == 422
    assert fake_client.completions.request is None


def test_chat_stream_reports_provider_failure_after_partial_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = fake_provider(monkeypatch)
    fake_client.completions.stream_chunks = [
        SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content="Partial text"))],
        ),
    ]
    fake_client.completions.stream_error = FakeProviderError()

    with TestClient(chat_api.app) as client:
        response = client.post(
            "/api/chat/stream",
            json={"messages": [{"role": "user", "content": "Help me"}]},
        )

    assert response.status_code == 200
    assert 'event: token\ndata: {"text": "Partial text"}' in response.text
    assert (
        'event: error\ndata: {"message": "The AI provider could not complete the response."}'
        in response.text
    )
    assert "event: done" not in response.text
    assert fake_client.completions.stream_closed is True


def test_chat_rejects_blank_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_client = fake_provider(monkeypatch)
    with TestClient(chat_api.app) as client:
        response = client.post(
            "/api/chat",
            json={"messages": [{"role": "user", "content": "   "}]},
        )

    assert response.status_code == 422
    assert fake_client.completions.request is None


def test_documents_route_is_available_on_chat_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_provider(monkeypatch)
    monkeypatch.setattr(docs_api, "STORE", {})

    with TestClient(chat_api.app) as client:
        response = client.get(
            "/documents",
            headers={"Origin": "http://localhost:5173"},
        )

    assert response.status_code == 200
    assert response.json() == []
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_clear_documents_deletes_all_documents(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_provider(monkeypatch)
    monkeypatch.setattr(docs_api, "STORE", {})

    with TestClient(chat_api.app) as client:
        created = client.post(
            "/documents",
            json={
                "title": "VPN setup",
                "text": "Install the client.",
                "source": "markdown",
            },
        )
        assert created.status_code == 201

        cleared = client.delete("/documents")

        assert cleared.status_code == 204
        assert cleared.content == b""
        assert client.get("/documents").json() == []


def test_ticket_agent_api_resumes_approved_thread(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    fake_provider(monkeypatch)
    monkeypatch.setattr(chat_api, "CHECKPOINT_PATH", tmp_path / "ticket-agent.sqlite")

    with TestClient(chat_api.app) as client:
        started = client.post(
            "/api/tickets/agent",
            json={
                "thread_id": "known-ticket-ui-test",
                "ticket_id": "T-1042",
                "question": "How much time remains?",
            },
        )
        assert started.status_code == 200
        assert started.json()["status"] == "awaiting_approval"
        assert started.json()["approval"]["ticket_found"] is True

        restored = client.get("/api/tickets/agent/known-ticket-ui-test")
        assert restored.status_code == 200
        assert restored.json()["status"] == "awaiting_approval"

        resumed = client.post(
            "/api/tickets/agent/known-ticket-ui-test/feedback",
            json={"feedback": "approve"},
        )
        assert resumed.status_code == 200
        assert resumed.json()["status"] == "completed"
        assert "280 SLA minutes remain" in resumed.json()["answer"]

        completed = client.get("/api/tickets/agent/known-ticket-ui-test")
        assert completed.status_code == 200
        assert completed.json()["status"] == "completed"


def test_ticket_agent_api_requires_feedback_for_unknown_ticket(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    fake_provider(monkeypatch)
    monkeypatch.setattr(chat_api, "CHECKPOINT_PATH", tmp_path / "unknown-ticket.sqlite")

    with TestClient(chat_api.app) as client:
        started = client.post(
            "/api/tickets/agent",
            json={
                "thread_id": "unknown-ticket-ui-test",
                "ticket_id": "T-9999",
                "question": "Can you update me?",
            },
        )
        approval = started.json()["approval"]
        assert approval["ticket_found"] is False
        assert "verified ticket details" in approval["instructions"]

        resumed = client.post(
            "/api/tickets/agent/unknown-ticket-ui-test/feedback",
            json={"feedback": "Verified: ticket is open with priority P2."},
        )

    assert resumed.status_code == 200
    assert resumed.json()["status"] == "completed"
    assert "priority P2" in resumed.json()["answer"]
    assert "not been independently verified" in resumed.json()["answer"]


@pytest.mark.parametrize("source", ["word", "pdf", "excel", "powerpoint", "text"])
def test_documents_accept_common_file_sources(
    monkeypatch: pytest.MonkeyPatch,
    source: str,
) -> None:
    fake_provider(monkeypatch)
    monkeypatch.setattr(docs_api, "STORE", {})

    with TestClient(chat_api.app) as client:
        response = client.post(
            "/documents",
            json={
                "title": f"{source} document",
                "text": "",
                "source": source,
            },
        )

    assert response.status_code == 201
    assert response.json()["source"] == source


def test_cors_preflight_allows_frontend_chat_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_provider(monkeypatch)

    with TestClient(chat_api.app) as client:
        response = client.options(
            "/api/chat",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "POST" in response.headers["access-control-allow-methods"]
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


def test_cors_preflight_allows_frontend_document_delete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_provider(monkeypatch)

    with TestClient(chat_api.app) as client:
        response = client.options(
            "/documents",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "DELETE",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "DELETE" in response.headers["access-control-allow-methods"]
