"""HTTP endpoints for starting and resuming ticket-answer approval threads."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from langgraph.types import Command
from pydantic import BaseModel, Field, field_validator

from atlas.ticket_agent import TicketState, pending_interrupts, thread_config

router = APIRouter(prefix="/api/tickets/agent", tags=["ticket agent"])


class TicketAgentStartRequest(BaseModel):
    thread_id: str = Field(min_length=1, max_length=128)
    ticket_id: str = Field(min_length=1, max_length=64)
    question: str = Field(min_length=1, max_length=1000)

    @field_validator("thread_id", "ticket_id", "question")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("Value must not be blank.")
        return text


class TicketAgentFeedbackRequest(BaseModel):
    feedback: str = Field(min_length=1, max_length=4000)

    @field_validator("feedback")
    @classmethod
    def strip_feedback(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("Feedback must not be blank.")
        return text


class TicketApproval(BaseModel):
    type: str
    ticket_id: str
    question: str
    ticket_found: bool
    draft_answer: str
    instructions: str


class TicketAgentResponse(BaseModel):
    thread_id: str
    status: Literal["awaiting_approval", "completed"]
    approval: TicketApproval | None = None
    answer: str | None = None


def get_graph(request: Request):
    graph = getattr(request.app.state, "ticket_agent_graph", None)
    if graph is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The ticket agent is not ready.",
        )
    return graph


def response_from_result(
    thread_id: str,
    result: dict[str, object],
) -> TicketAgentResponse:
    interrupts = result.get("__interrupt__", [])
    if interrupts:
        return TicketAgentResponse(
            thread_id=thread_id,
            status="awaiting_approval",
            approval=TicketApproval.model_validate(interrupts[0].value),
        )
    return TicketAgentResponse(
        thread_id=thread_id,
        status="completed",
        answer=str(result.get("answer", "")),
    )


@router.post("", response_model=TicketAgentResponse, operation_id="startTicketAgent")
async def start_ticket_agent(
    body: TicketAgentStartRequest,
    request: Request,
) -> TicketAgentResponse:
    graph = get_graph(request)
    config = thread_config(body.thread_id)
    snapshot = await graph.aget_state(config)
    if snapshot is not None and pending_interrupts(snapshot.tasks):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="This thread is already waiting for human feedback.",
        )

    initial_state: TicketState = {
        "ticket_id": body.ticket_id,
        "question": body.question,
        "ticket": None,
        "draft_answer": "",
        "human_feedback": "",
        "answer": "",
    }
    result = await graph.ainvoke(initial_state, config=config)
    return response_from_result(body.thread_id, result)


@router.get(
    "/{thread_id}",
    response_model=TicketAgentResponse,
    operation_id="getTicketAgentThread",
)
async def get_ticket_agent_thread(
    thread_id: str,
    request: Request,
) -> TicketAgentResponse:
    graph = get_graph(request)
    snapshot = await graph.aget_state(thread_config(thread_id))
    if snapshot is None or not snapshot.values:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail="No saved ticket-agent thread was found.",
        )

    interrupts = pending_interrupts(snapshot.tasks)
    if interrupts:
        return TicketAgentResponse(
            thread_id=thread_id,
            status="awaiting_approval",
            approval=TicketApproval.model_validate(interrupts[0].value),
        )

    answer = snapshot.values.get("answer")
    if not isinstance(answer, str) or not answer:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="The saved ticket-agent thread is not awaiting feedback or complete.",
        )
    return TicketAgentResponse(
        thread_id=thread_id,
        status="completed",
        answer=answer,
    )


@router.post(
    "/{thread_id}/feedback",
    response_model=TicketAgentResponse,
    operation_id="resumeTicketAgent",
)
async def resume_ticket_agent(
    thread_id: str,
    body: TicketAgentFeedbackRequest,
    request: Request,
) -> TicketAgentResponse:
    graph = get_graph(request)
    config = thread_config(thread_id)
    snapshot = await graph.aget_state(config)
    if snapshot is None or not pending_interrupts(snapshot.tasks):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="This thread has no pending human approval to resume.",
        )

    result = await graph.ainvoke(Command(resume=body.feedback), config=config)
    return response_from_result(thread_id, result)
