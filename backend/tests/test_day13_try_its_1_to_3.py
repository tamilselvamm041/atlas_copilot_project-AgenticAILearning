from day13_try_it_1_to_3 import (
    SAMPLE_TICKETS,
    FakeStructuredModel,
    FakeToolCallingModel,
    build_answer_chain,
    build_intent_chain,
    build_parallel_summary,
    build_router,
    classify_text,
    get_ticket,
    run_ticket_tool_round_trip,
)
from langchain_core.language_models.fake_chat_models import FakeListChatModel


def test_parallel_summary_and_severity_returns_both_values():
    result = build_parallel_summary().invoke({"ticket": SAMPLE_TICKETS[0]})

    assert result["summary"].startswith("Support issue:")
    assert result["severity"] == "high"


def test_router_sends_questions_to_three_distinct_paths():
    router = build_router()
    questions = [
        "VPN keeps disconnecting. What should I do?",
        "Hi, how are you?",
        "Can you write me a poem?",
    ]

    answers = [router.invoke({"question": question}) for question in questions]

    assert [classify_text(question) for question in questions] == [
        "kb",
        "chat",
        "other",
    ]
    assert answers[0].startswith("KB path:")
    assert answers[1].startswith("Chat path:")
    assert answers[2].startswith("Other path:")
    assert "chat" not in classify_text("This ticket is delayed.")


def test_structured_classifier_streaming_answer_and_ticket_tool():
    intent = build_intent_chain(FakeStructuredModel()).invoke(
        {"question": "VPN drops at home"}
    )
    chain = build_answer_chain(
        FakeListChatModel(responses=["Try lowering the VPN MTU."])
    )
    answer_chunks = list(chain.stream({"question": "VPN drops at home"}))
    tool_answer = run_ticket_tool_round_trip(FakeToolCallingModel())
    ticket = get_ticket.invoke({"ticket_id": "T-1042"})

    assert intent.kind == "kb"
    assert len(answer_chunks) > 1
    assert "".join(answer_chunks) == "Try lowering the VPN MTU."
    assert "T-1042 is open" in tool_answer
    assert ticket["id"] == "T-1042"
