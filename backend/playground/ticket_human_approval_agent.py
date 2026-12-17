"""Terminal entry point for the checkpointed LangGraph ticket approval demo."""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Iterable
from typing import Any

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from atlas.ticket_agent import (
    CHECKPOINT_PATH,
    TicketState,
    build_graph,
    pending_interrupts,
    thread_config,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Answer a ticket query with human approval and resumable checkpoints."
    )
    parser.add_argument(
        "--thread-id",
        required=True,
        help="Stable conversation ID; reuse it with --feedback to resume.",
    )
    parser.add_argument(
        "--ticket-id",
        help="Ticket to look up. Required for the first invocation.",
    )
    parser.add_argument(
        "--question",
        default="Please provide an update about this ticket.",
        help="The user's question about the ticket.",
    )
    parser.add_argument(
        "--feedback",
        help="Human response for a paused approval. Use 'approve', 'reject', or replacement/details.",
    )
    args = parser.parse_args()
    if not args.thread_id.strip():
        parser.error("--thread-id cannot be empty.")
    if args.feedback is None and not args.ticket_id:
        parser.error("--ticket-id is required unless resuming with --feedback.")
    if args.feedback is not None and not args.feedback.strip():
        parser.error("--feedback cannot be empty.")
    if args.ticket_id is not None and not args.ticket_id.strip():
        parser.error("--ticket-id cannot be empty.")
    return args


def format_interrupts(interrupts: Iterable[object]) -> str:
    values = [getattr(item, "value", item) for item in interrupts]
    return json.dumps(values, indent=2, ensure_ascii=False)


async def run(args: argparse.Namespace) -> None:
    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    config = thread_config(args.thread_id)

    async with AsyncSqliteSaver.from_conn_string(str(CHECKPOINT_PATH)) as saver:
        await saver.setup()
        graph = build_graph(saver)
        snapshot = await graph.aget_state(config)
        saved_interrupts = (
            pending_interrupts(snapshot.tasks) if snapshot is not None else []
        )

        if args.feedback is not None:
            if not saved_interrupts:
                raise ValueError(
                    f"Thread {args.thread_id!r} has no pending approval to resume."
                )
            result = await graph.ainvoke(Command(resume=args.feedback), config=config)
        else:
            if saved_interrupts:
                approval = saved_interrupts[0].value
                feedback_example = (
                    "PASTE VERIFIED TICKET DETAILS HERE"
                    if not approval["ticket_found"]
                    else "approve"
                )
                print("This thread is already waiting for human feedback:")
                print(format_interrupts(saved_interrupts))
                print(
                    f"\nResume with --thread-id {args.thread_id!r} "
                    f'--feedback "{feedback_example}".'
                )
                return

            initial_state: TicketState = {
                "ticket_id": args.ticket_id.strip(),
                "question": args.question.strip(),
                "ticket": None,
                "draft_answer": "",
                "human_feedback": "",
                "answer": "",
            }
            result = await graph.ainvoke(initial_state, config=config)

    interrupts: list[Any] = result.get("__interrupt__", [])
    if interrupts:
        approval = interrupts[0].value
        feedback_example = (
            "PASTE VERIFIED TICKET DETAILS HERE"
            if not approval["ticket_found"]
            else "approve"
        )
        print("Human approval is required. The graph checkpoint has been saved.")
        print(format_interrupts(interrupts))
        print(
            "\nResume this checkpoint in a new process with:\n"
            f'uv run python playground/ticket_human_approval_agent.py '
            f'--thread-id "{args.thread_id}" --feedback "{feedback_example}"'
        )
        return

    print(f"Thread: {args.thread_id}")
    print(f"Answer: {result['answer']}")


def main() -> None:
    asyncio.run(run(parse_args()))


if __name__ == "__main__":
    main()
