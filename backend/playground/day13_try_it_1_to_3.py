"""Day 13 Try its 1-3: runnables, composition, structured output, and a tool."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from pathlib import Path
from typing import Any, Literal

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import (
    Runnable,
    RunnableBranch,
    RunnableLambda,
    RunnableParallel,
    RunnablePassthrough,
)
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_TICKETS = [
    "VPN drops every 10 minutes at home after the 2.4 update.",
    "Password reset link expired before I could use it.",
    "Printer is offline and will not print my report.",
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_prefix="ATLAS_",
    )

    atlas_llm_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="ATLAS_LLM_API_KEY",
    )
    openai_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="OPENAI_API_KEY",
    )
    llm_model: str = Field(default="gpt-4o-mini", validation_alias="ATLAS_LLM_MODEL")
    llm_base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias="ATLAS_LLM_BASE_URL",
    )


class Intent(BaseModel):
    kind: Literal["kb", "chat", "other"] = Field(
        description="Whether this is a knowledge-base question, small talk, or other"
    )


TICKETS = {
    "T-1042": {
        "id": "T-1042",
        "status": "open",
        "summary": "VPN drops every 10 minutes at home.",
        "team": "network",
    },
    "T-1043": {
        "id": "T-1043",
        "status": "resolved",
        "summary": "Password reset link expired.",
        "team": "identity",
    },
}


def summarize_ticket(ticket: str) -> str:
    sentence = ticket.strip().rstrip(".")
    return f"Support issue: {sentence}."


def classify_text(question: str) -> str:
    normalized = question.casefold()
    if re.search(r"\b(hello|hi|thanks)\b|how are you", normalized):
        return "chat"
    if re.search(r"\b(vpn|password|error|drive|wi-?fi|printer)\b", normalized):
        return "kb"
    return "other"


def create_live_model() -> ChatOpenAI:
    settings = Settings()
    api_key = next(
        (
            secret.get_secret_value().strip()
            for secret in (settings.atlas_llm_api_key, settings.openai_api_key)
            if secret is not None and secret.get_secret_value().strip()
        ),
        None,
    )
    if api_key is None:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env to use --live."
        )
    return ChatOpenAI(
        model=settings.llm_model,
        api_key=api_key,
        base_url=settings.llm_base_url,
        temperature=0,
    )


def fake_chat(response: str = "A concise support answer.") -> FakeListChatModel:
    return FakeListChatModel(responses=[response], name="fake_chat")


async def print_events(runnable: Runnable, input_value: object) -> list[str]:
    names = []
    async for event in runnable.astream_events(input_value, version="v2"):
        event_name = f"{event['event']} | {event['name']}"
        names.append(event_name)
        print(f"  {event_name}")
    return names


def try_it_1(live_model: ChatOpenAI | None = None) -> None:
    print("\n=== Try it 1: the runnable interface ===")
    summarize = RunnableLambda(summarize_ticket, name="summarize")

    print("summarize.invoke:", summarize.invoke(SAMPLE_TICKETS[0]))
    print("summarize.batch:", summarize.batch(SAMPLE_TICKETS))
    summary_chunks = list(summarize.stream(SAMPLE_TICKETS[0]))
    print("summarize.stream chunk count:", len(summary_chunks))
    print("summarize.astream_events:")
    asyncio.run(print_events(summarize, SAMPLE_TICKETS[0]))

    model = live_model or fake_chat("A concise ticket summary.")
    ticket_prompt = ChatPromptTemplate.from_messages(
        [("human", "Summarize this support ticket in one sentence: {ticket}")]
    )
    chat_chain = (ticket_prompt | model | StrOutputParser()).with_config(
        run_name="ticket_summary"
    )
    print("model.invoke:", chat_chain.invoke({"ticket": SAMPLE_TICKETS[0]}))

    batch_model = live_model or FakeListChatModel(
        responses=["VPN issue.", "Password issue.", "Printer issue."],
        name="fake_batch_model",
    )
    batch_chain = ticket_prompt | batch_model | StrOutputParser()
    print(
        "model.batch:",
        batch_chain.batch([{"ticket": ticket} for ticket in SAMPLE_TICKETS]),
    )

    stream_model = live_model or fake_chat("VPN drops at home.")
    stream_chain = ticket_prompt | stream_model | StrOutputParser()
    answer_chunks = list(stream_chain.stream({"ticket": SAMPLE_TICKETS[0]}))
    print("model.stream chunk count:", len(answer_chunks))
    print("model.stream output:", "".join(answer_chunks))
    print("model.astream_events:")
    events_model = live_model or fake_chat("Events show model lifecycle.")
    asyncio.run(
        print_events(
            ticket_prompt | events_model | StrOutputParser(),
            {"ticket": SAMPLE_TICKETS[0]},
        )
    )


def build_parallel_summary():
    def summary(inputs: dict) -> str:
        return summarize_ticket(inputs["ticket"])

    def severity(inputs: dict) -> str:
        ticket = inputs["ticket"].casefold()
        if any(term in ticket for term in ("cannot", "expired", "drops")):
            return "high"
        return "medium"

    return RunnableParallel(
        summary=RunnableLambda(summary, name="summarize_ticket"),
        severity=RunnableLambda(severity, name="classify_severity"),
    ).with_config(run_name="summary_and_severity")


def build_router() -> Runnable:
    def classify(inputs: dict) -> str:
        return classify_text(inputs["question"])

    def pick(inputs: dict) -> str:
        return inputs["intent"]

    branches = {
        "kb": RunnableLambda(
            lambda inputs: (
                "KB path: answer from support documents - "
                f"{inputs['payload']['question']}"
            ),
            name="kb_answer",
        ),
        "chat": RunnableLambda(
            lambda inputs: f"Chat path: hello! - {inputs['payload']['question']}",
            name="smalltalk_answer",
        ),
        "other": RunnableLambda(
            lambda inputs: (
                "Other path: this request is outside support - "
                f"{inputs['payload']['question']}"
            ),
            name="other_refusal",
        ),
    }
    return (
        RunnablePassthrough.assign(
            intent=RunnableLambda(classify, name="classify_intent")
        )
        | RunnableParallel(
            payload=RunnablePassthrough(),
            route=RunnableLambda(pick, name="pick_route"),
        )
        | RunnableBranch(
            (lambda value: value["route"] == "kb", branches["kb"]),
            (lambda value: value["route"] == "chat", branches["chat"]),
            branches["other"],
        )
    ).with_config(run_name="day13_router")


def try_it_2() -> None:
    print("\n=== Try it 2: compose ===")
    parallel = build_parallel_summary()
    print("summary + severity:", parallel.invoke({"ticket": SAMPLE_TICKETS[0]}))

    router = build_router()
    questions = [
        "VPN keeps disconnecting. What should I do?",
        "Hi, how are you?",
        "Can you write me a poem about the moon?",
    ]
    for question in questions:
        print(f"{classify_text(question):>5}: {router.invoke({'question': question})}")
    print("Runnable graph:")
    router.get_graph().print_ascii()


def build_intent_chain(model: Any) -> Runnable:
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                (
                    "Classify the request as kb (IT support knowledge), chat "
                    "(greeting or small talk), or other. Return only the schema."
                ),
            ),
            ("human", "{question}"),
        ]
    )
    return (prompt | model.with_structured_output(Intent)).with_config(
        run_name="classify_intent"
    )


class FakeStructuredModel:
    def with_structured_output(self, schema: type[Intent]) -> Runnable:
        def classify(prompt_value) -> Intent:
            messages = prompt_value.to_messages()
            return schema(kind=classify_text(str(messages[-1].content)))

        return RunnableLambda(classify, name="fake_structured_intent")


def build_answer_chain(model: Runnable) -> Runnable:
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                (
                    "You are a clear IT support assistant. Be concise and do not "
                    "claim that you performed actions."
                ),
            ),
            ("human", "{question}"),
        ]
    )
    return (
        prompt
        | model.with_config(run_name="answer_llm", tags=["answer"])
        | StrOutputParser().with_config(run_name="answer_text")
    ).with_config(run_name="answer_chain")


@tool
def get_ticket(ticket_id: str) -> dict:
    """Get one support ticket by id, for example T-1042."""
    ticket = TICKETS.get(ticket_id)
    if ticket is None:
        return {"error": f"Ticket {ticket_id} was not found."}
    return ticket


class FakeToolCallingModel:
    def __init__(self) -> None:
        self.tools = []

    def bind_tools(self, tools: list, **kwargs) -> FakeToolCallingModel:
        self.tools = tools
        return self

    def invoke(self, messages: list) -> AIMessage:
        if not any(isinstance(message, ToolMessage) for message in messages):
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": self.tools[0].name,
                        "args": {"ticket_id": "T-1042"},
                        "id": "call-ticket-1042",
                        "type": "tool_call",
                    }
                ],
            )
        result = json.loads(messages[-1].content)
        return AIMessage(content=f"Ticket {result['id']} is {result['status']}.")


def run_ticket_tool_round_trip(model) -> str:
    tool_model = model.bind_tools([get_ticket], tool_choice="get_ticket")
    messages = [HumanMessage(content="Use get_ticket to check T-1042's status.")]
    ai_message = tool_model.invoke(messages)
    if not ai_message.tool_calls:
        raise RuntimeError("The model did not request the get_ticket tool.")
    messages.append(ai_message)
    for call in ai_message.tool_calls:
        if call["name"] != get_ticket.name:
            raise ValueError(f"Unexpected tool requested: {call['name']}")
        messages.append(get_ticket.invoke(call))
    final = model.invoke(messages)
    if not isinstance(final.content, str) or not final.content.strip():
        raise RuntimeError("The model returned an empty final answer.")
    return final.content


def try_it_3(live_model: ChatOpenAI | None = None) -> None:
    print("\n=== Try it 3: prompt, model, parser, tool ===")
    small_model = live_model or fake_chat('{"kind":"kb"}')
    if live_model is not None:
        classifier_model = small_model
    else:
        classifier_model = FakeStructuredModel()
    classify = build_intent_chain(classifier_model)
    for question in (
        "VPN keeps disconnecting at home.",
        "Hello there!",
        "Can you draw a picture?",
    ):
        result = classify.invoke({"question": question})
        print(f"{result.kind:>5}: {question}")

    answer_model = live_model or fake_chat("Try setting the VPN MTU to 1400.")
    answer = build_answer_chain(answer_model)
    chunks = list(answer.stream({"question": "VPN drops at home. Any suggestions?"}))
    print("streamed answer:", "".join(chunks))
    print("answer token chunks:", len(chunks))

    if live_model is None:
        tool_model = FakeToolCallingModel()
    else:
        tool_model = live_model
    print("tool round trip:", run_ticket_tool_round_trip(tool_model))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Use the configured ChatOpenAI model instead of local fake models.",
    )
    args = parser.parse_args()
    model = create_live_model() if args.live else None
    try:
        try_it_1(model)
        try_it_2()
        try_it_3(model)
    finally:
        if model is not None:
            model.root_client.close()


if __name__ == "__main__":
    main()
