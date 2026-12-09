"""Standalone Server-Sent Events demo for Day 8 Try it 5."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)

app = FastAPI(title="Atlas Streaming Demo")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)


class StreamRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=500)

    @field_validator("prompt")
    @classmethod
    def prompt_must_not_be_blank(cls, value: str) -> str:
        prompt = value.strip()
        if not prompt:
            raise ValueError("prompt must not be blank")
        return prompt


def event_frame(event: str, data: dict[str, str]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def response_words(prompt: str) -> list[str]:
    prompt_words = prompt.split()
    if prompt_words and prompt_words[-1][-1] not in ".!?":
        prompt_words[-1] += "."
    return [
        "I",
        "received",
        "your",
        "message",
        "about",
        *prompt_words,
        "This",
        "reply",
        "is",
        "streamed",
        "one",
        "word",
        "at",
        "a",
        "time",
        "from",
        "the",
        "scratch",
        "FastAPI",
        "app.",
    ]


async def stream_answer(
    request: Request,
    prompt: str,
    fail: bool,
) -> AsyncIterator[str]:
    sent = 0
    words = response_words(prompt)
    try:
        for index, word in enumerate(words, start=1):
            if await request.is_disconnected():
                logger.info("Client disconnected from POST /stream after %d tokens", sent)
                return
            if fail and index == 21:
                yield event_frame("error", {"message": "Demo stream failed after 20 words."})
                return

            yield event_frame("token", {"text": word})
            sent += 1
            if index < len(words):
                await asyncio.sleep(0.05)

        yield event_frame("done", {"message": "Stream complete."})
    except asyncio.CancelledError:
        logger.info("Client disconnected from POST /stream after %d tokens", sent)
        raise


@app.post("/stream")
async def stream(
    body: StreamRequest,
    request: Request,
    fail: bool = False,
) -> StreamingResponse:
    return StreamingResponse(
        stream_answer(request, body.prompt, fail),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
