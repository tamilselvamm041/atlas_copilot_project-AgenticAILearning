import pytest
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command
from ticket_human_approval_agent import (
    build_graph,
    thread_config,
)


@pytest.mark.asyncio
async def test_ticket_approval_resumes_from_sqlite_checkpoint(tmp_path):
    database = tmp_path / "approval.sqlite"
    config = thread_config("known-ticket-test")
    initial_state = {
        "ticket_id": "T-1042",
        "question": "How much time remains?",
        "ticket": None,
        "draft_answer": "",
        "human_feedback": "",
        "answer": "",
    }

    async with AsyncSqliteSaver.from_conn_string(str(database)) as saver:
        await saver.setup()
        graph = build_graph(saver)
        paused = await graph.ainvoke(initial_state, config=config)
        snapshot = await graph.aget_state(config)

    assert paused["__interrupt__"][0].value["ticket_found"] is True
    assert "280 SLA minutes remain" in paused["__interrupt__"][0].value["draft_answer"]
    assert snapshot is not None
    assert snapshot.next == ("human_approval",)
    assert snapshot.tasks[0].interrupts

    async with AsyncSqliteSaver.from_conn_string(str(database)) as saver:
        await saver.setup()
        graph = build_graph(saver)
        resumed = await graph.ainvoke(Command(resume="approve"), config=config)

    assert resumed["answer"].startswith("T-1042 is open")
    assert resumed["human_feedback"] == "approve"


@pytest.mark.asyncio
async def test_unknown_ticket_requests_human_details_before_answer(tmp_path):
    database = tmp_path / "unknown-ticket.sqlite"
    config = thread_config("unknown-ticket-test")
    initial_state = {
        "ticket_id": "T-9999",
        "question": "What is happening with my ticket?",
        "ticket": None,
        "draft_answer": "",
        "human_feedback": "",
        "answer": "",
    }

    async with AsyncSqliteSaver.from_conn_string(str(database)) as saver:
        await saver.setup()
        graph = build_graph(saver)
        paused = await graph.ainvoke(initial_state, config=config)

    approval = paused["__interrupt__"][0].value
    assert approval["ticket_found"] is False
    assert "Provide verified ticket details" in approval["instructions"]

    async with AsyncSqliteSaver.from_conn_string(str(database)) as saver:
        await saver.setup()
        graph = build_graph(saver)
        resumed = await graph.ainvoke(
            Command(resume="Verified: ticket is open, priority P2."),
            config=config,
        )

    assert "not in the local sample records" in resumed["answer"]
    assert "priority P2" in resumed["answer"]
    assert "not been independently verified" in resumed["answer"]
