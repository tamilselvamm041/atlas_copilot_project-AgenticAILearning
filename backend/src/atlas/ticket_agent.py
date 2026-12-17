"""Shared LangGraph ticket-answer workflow and persistent checkpoint location."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

BACKEND_ROOT = Path(__file__).resolve().parents[2]
CHECKPOINT_PATH = BACKEND_ROOT / ".cache" / "ticket_approval_checkpoints.sqlite"

TICKETS: dict[str, dict[str, str | int]] = {
    "T-1042": {
        "status": "open",
        "priority": "P2",
        "title": "VPN drops every 10 minutes",
        "opened_min_ago": 200,
        "sla_h": 8,
    },
    "T-1043": {
        "status": "waiting-on-customer",
        "priority": "P3",
        "title": "Printer shows offline",
        "opened_min_ago": 1500,
        "sla_h": 24,
    },
    "T-1050": {
        "status": "closed",
        "priority": "P1",
        "title": "Lost MFA device",
        "opened_min_ago": 3000,
        "sla_h": 4,
    },
}

TICKET_ACTIONS = {
    "T-1042": "Check that UDP ports 500 and 4500 are allowed on the home router.",
    "T-1043": "Power-cycle the printer, then remove and re-add it under Printers and scanners.",
    "T-1050": "The service desk must verify the user's identity before resetting MFA.",
}


class TicketState(TypedDict):
    ticket_id: str
    question: str
    ticket: dict[str, str | int] | None
    draft_answer: str
    human_feedback: str
    answer: str


def pending_interrupts(tasks: Iterable[object]) -> list[object]:
    return [
        item
        for task in tasks
        for item in getattr(task, "interrupts", ())
    ]


def build_draft(
    ticket_id: str,
    question: str,
    ticket: dict[str, str | int] | None,
) -> str:
    if ticket is None:
        return (
            f"I couldn't find {ticket_id} in the sample ticket records, so I can't "
            f"verify an answer to: {question}"
        )

    status = str(ticket["status"])
    priority = str(ticket["priority"])
    title = str(ticket["title"])
    opened_min_ago = int(ticket["opened_min_ago"])
    sla_minutes = int(ticket["sla_h"]) * 60
    answer = (
        f"{ticket_id} is {status} (priority {priority}): {title}. "
        f"It was opened {opened_min_ago} minutes ago."
    )
    if status == "waiting-on-customer":
        answer += (
            " The SLA clock pauses while waiting on the customer, so the remaining "
            "SLA time can't be calculated without the paused duration."
        )
    elif status != "closed":
        remaining = sla_minutes - opened_min_ago
        if remaining >= 0:
            answer += f" Approximately {remaining} SLA minutes remain."
        else:
            answer += f" The SLA target was exceeded by {abs(remaining)} minutes."

    action = TICKET_ACTIONS.get(ticket_id)
    if action:
        answer += f" Suggested next step: {action}"
    return answer


def lookup_ticket(state: TicketState) -> dict[str, object]:
    ticket = TICKETS.get(state["ticket_id"])
    return {
        "ticket": ticket,
        "draft_answer": build_draft(state["ticket_id"], state["question"], ticket),
    }


def human_approval(state: TicketState) -> dict[str, str]:
    is_unknown_ticket = state["ticket"] is None
    instructions = (
        "This ticket is not in the local sample records. Provide verified ticket "
        "details or reject the response."
        if is_unknown_ticket
        else "Reply 'approve' to send this answer, 'reject' to stop, or provide "
        "replacement wording."
    )
    feedback = interrupt(
        {
            "type": "ticket_answer_approval",
            "ticket_id": state["ticket_id"],
            "question": state["question"],
            "ticket_found": not is_unknown_ticket,
            "draft_answer": state["draft_answer"],
            "instructions": instructions,
        }
    )
    if not isinstance(feedback, str) or not feedback.strip():
        raise ValueError("Human feedback must be a non-empty string.")

    normalized = feedback.strip().casefold()
    if normalized in {"reject", "rejected", "deny", "no"}:
        answer = "A human reviewer rejected this response. No answer was sent."
    elif state["ticket"] is None:
        answer = (
            f"{state['ticket_id']} is not in the local sample records. "
            "A human reviewer provided these details, which have not been "
            f"independently verified: {feedback.strip()}"
        )
    elif normalized in {"approve", "approved", "yes", "y"}:
        answer = state["draft_answer"]
    else:
        answer = f"Human-reviewed response for {state['ticket_id']}: {feedback.strip()}"

    return {"human_feedback": feedback.strip(), "answer": answer}


def build_graph(checkpointer: AsyncSqliteSaver):
    graph = StateGraph(TicketState)
    graph.add_node("lookup_ticket", lookup_ticket)
    graph.add_node("human_approval", human_approval)
    graph.add_edge(START, "lookup_ticket")
    graph.add_edge("lookup_ticket", "human_approval")
    graph.add_edge("human_approval", END)
    return graph.compile(checkpointer=checkpointer)


def thread_config(thread_id: str) -> dict[str, object]:
    return {"configurable": {"thread_id": thread_id}}
