import json

import pytest
from fastapi.testclient import TestClient

import stream_demo


def parse_events(body: str) -> list[tuple[str, dict[str, str]]]:
    events = []
    for frame in body.strip().split("\n\n"):
        lines = frame.splitlines()
        event = next(line.removeprefix("event: ") for line in lines if line.startswith("event: "))
        data = next(line.removeprefix("data: ") for line in lines if line.startswith("data: "))
        events.append((event, json.loads(data)))
    return events


@pytest.fixture
def no_stream_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    async def skip_delay(_: float) -> None:
        return None

    monkeypatch.setattr(stream_demo.asyncio, "sleep", skip_delay)


def test_stream_sends_assistant_response_and_completes(no_stream_delay: None) -> None:
    with TestClient(stream_demo.app) as client:
        response = client.post("/stream", json={"prompt": "VPN drops daily"})

    events = parse_events(response.text)
    tokens = [data["text"] for event, data in events if event == "token"]

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert " ".join(tokens) == (
        "I received your message about VPN drops daily. This reply is streamed one "
        "word at a time from the scratch FastAPI app."
    )
    assert events[-1] == ("done", {"message": "Stream complete."})


def test_stream_emits_error_after_twenty_tokens(no_stream_delay: None) -> None:
    with TestClient(stream_demo.app) as client:
        response = client.post("/stream?fail=true", json={"prompt": "VPN drops daily"})

    events = parse_events(response.text)

    assert sum(event == "token" for event, _ in events) == 20
    assert events[-1] == (
        "error",
        {"message": "Demo stream failed after 20 words."},
    )


@pytest.mark.parametrize("prompt", ["", "   "])
def test_stream_rejects_blank_prompt(prompt: str) -> None:
    with TestClient(stream_demo.app) as client:
        response = client.post("/stream", json={"prompt": prompt})

    assert response.status_code == 422


def test_stream_allows_frontend_origin(no_stream_delay: None) -> None:
    with TestClient(stream_demo.app) as client:
        response = client.post(
            "/stream",
            json={"prompt": "Help me"},
            headers={"Origin": "http://localhost:5173"},
        )

    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_stream_response_uses_the_submitted_prompt() -> None:
    assert " ".join(stream_demo.response_words("this is stream")) == (
        "I received your message about this is stream. This reply is streamed one "
        "word at a time from the scratch FastAPI app."
    )
