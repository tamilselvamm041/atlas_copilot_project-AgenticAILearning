"""Local chat API that keeps provider credentials on the server."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal, Self

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from openai import APIError, AsyncOpenAI
from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from atlas.ingest.docs_api import router as documents_router
from atlas.ticket_agent import CHECKPOINT_PATH
from atlas.ticket_agent import build_graph as build_ticket_agent_graph
from atlas.tickets_api import router as tickets_router

BACKEND_ROOT = Path(__file__).resolve().parents[2]
SYSTEM_PROMPT = (
    "You are Atlas, a helpful IT support assistant. Give clear, concise, "
    "practical answers. Ask a clarifying question when needed. Never claim "
    "that you performed an action."
)
logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_prefix="ATLAS_",
        extra="ignore",
    )

    atlas_llm_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="ATLAS_LLM_API_KEY",
    )
    openai_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="OPENAI_API_KEY",
    )
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str = "https://api.openai.com/v1"


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        content = value.strip()
        if not content:
            raise ValueError("message content must not be blank")
        return content


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def last_message_must_be_from_user(self) -> Self:
        if self.messages[-1].role != "user":
            raise ValueError("the last message must be from the user")
        return self


class ChatResponse(BaseModel):
    reply: str


class APIErrorResponse(BaseModel):
    detail: str


def get_llm_client(request: Request) -> AsyncOpenAI:
    client = getattr(request.app.state, "llm_client", None)
    if client is None:
        raise HTTPException(status_code=503, detail="The chat service is not ready.")
    return client


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    api_key = ""
    for secret in (settings.atlas_llm_api_key, settings.openai_api_key):
        if secret is not None:
            api_key = secret.get_secret_value().strip()
            if api_key:
                break
    if not api_key:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env."
        )

    client = AsyncOpenAI(
        api_key=api_key,
        base_url=settings.llm_base_url,
        timeout=30.0,
        max_retries=2,
    )
    app.state.llm_client = client
    app.state.llm_model = settings.llm_model
    try:
        CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
        async with AsyncSqliteSaver.from_conn_string(str(CHECKPOINT_PATH)) as saver:
            await saver.setup()
            app.state.ticket_agent_graph = build_ticket_agent_graph(saver)
            yield
    finally:
        app.state.ticket_agent_graph = None
        await client.close()


app = FastAPI(title="Atlas Chat API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)
app.include_router(documents_router)
app.include_router(tickets_router)


def event_frame(event: str, data: dict[str, str]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@app.get("/api/health", operation_id="getApiHealth")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/api/chat",
    response_model=ChatResponse,
    operation_id="sendChatMessage",
    responses={
        502: {"model": APIErrorResponse, "description": "The chat provider failed."},
        503: {"model": APIErrorResponse, "description": "The chat service is unavailable."},
    },
)
async def chat(
    body: ChatRequest,
    request: Request,
    client: Annotated[AsyncOpenAI, Depends(get_llm_client)],
) -> ChatResponse:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *[message.model_dump() for message in body.messages],
    ]

    try:
        completion = await client.chat.completions.create(
            model=request.app.state.llm_model,
            messages=messages,
            max_tokens=500,
        )
    except APIError as exc:
        logger.warning("AI provider request failed (%s).", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="The AI provider could not complete the request.",
        ) from exc

    if not completion.choices:
        raise HTTPException(status_code=502, detail="The AI returned no response.")

    reply = completion.choices[0].message.content
    if not reply or not reply.strip():
        raise HTTPException(status_code=502, detail="The AI returned an empty reply.")

    return ChatResponse(reply=reply.strip())


async def stream_chat_response(
    body: ChatRequest,
    request: Request,
    client: AsyncOpenAI,
) -> AsyncIterator[str]:
    yield event_frame("status", {"message": "Connecting to Atlas..."})
    stream = None
    response_text = ""
    try:
        stream = await client.chat.completions.create(
            model=request.app.state.llm_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                *[message.model_dump() for message in body.messages],
            ],
            max_tokens=500,
            stream=True,
        )
        async for chunk in stream:
            if await request.is_disconnected():
                logger.info("Client disconnected from POST /api/chat/stream")
                return
            for choice in chunk.choices:
                content = choice.delta.content
                if isinstance(content, str) and content:
                    response_text += content
                    yield event_frame("token", {"text": content})

        if not response_text.strip():
            yield event_frame("error", {"message": "The AI returned an empty response."})
            return

        yield event_frame("done", {"message": "Response complete."})
    except asyncio.CancelledError:
        logger.info("Client disconnected from POST /api/chat/stream")
        raise
    except APIError as exc:
        logger.warning("AI provider stream failed (%s).", type(exc).__name__)
        yield event_frame(
            "error",
            {"message": "The AI provider could not complete the response."},
        )
    finally:
        if stream is not None:
            await stream.close()


@app.post(
    "/api/chat/stream",
    operation_id="streamChatMessage",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "Server-sent chat status, token, done, or error events.",
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
        },
        503: {"model": APIErrorResponse, "description": "The chat service is unavailable."},
    },
)
async def stream_chat(
    body: ChatRequest,
    request: Request,
    client: Annotated[AsyncOpenAI, Depends(get_llm_client)],
) -> StreamingResponse:
    return StreamingResponse(
        stream_chat_response(body, request, client),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
