"""Day 15: a tool-calling support agent implemented as a LangGraph state graph."""

from __future__ import annotations

import argparse
import operator
import os
import uuid
from pathlib import Path
from typing import Annotated, Any, TypedDict

from day14_handbuilt_agent import (
    GOAL,
    SYSTEM_PROMPT,
    TOOLS,
    BudgetExceededEvent,
    ScriptedChat,
    Step,
    ToolCall,
    assistant_tool_message,
    build_fallback_response,
    create_live_model,
    dispatch,
)
from langgraph.graph import END, START, StateGraph
from langsmith import Client
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]


class GraphSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / ".env", extra="ignore")

    langsmith_api_key: SecretStr | None = Field(
        default=None, validation_alias="LANGSMITH_API_KEY"
    )
    langsmith_endpoint: str = Field(
        default="https://api.smith.langchain.com",
        validation_alias="LANGSMITH_ENDPOINT",
    )
    langsmith_agent_id: str = Field(
        default="atlas-copilot", validation_alias="LANGSMITH_AGENT_ID"
    )
    langsmith_agent_environment: str = Field(
        default="local", validation_alias="LANGSMITH_AGENT_ENVIRONMENT"
    )
    langsmith_workspace_id: str | None = Field(
        default=None, validation_alias="LANGSMITH_WORKSPACE_ID"
    )


class AgentState(TypedDict):
    messages: Annotated[list[dict[str, Any]], operator.add]
    model_calls: int
    max_model_calls: int
    tool_steps: Annotated[list[Step], operator.add]
    stop_reason: str
    budget_event: dict[str, Any] | None
    answer: str


def configure_langsmith() -> Client:
    settings = GraphSettings()
    if settings.langsmith_api_key is None:
        raise RuntimeError(
            "Set LANGSMITH_API_KEY in backend/.env to enable LangSmith tracing."
        )
    api_key = settings.langsmith_api_key.get_secret_value().strip()
    if not api_key:
        raise RuntimeError("LANGSMITH_API_KEY is empty.")

    for legacy_name in (
        "LANGSMITH_PROJECT",
        "LANGCHAIN_PROJECT",
        "LANGCHAIN_SESSION",
        "LANGCHAIN_API_KEY",
        "LANGCHAIN_ENDPOINT",
    ):
        os.environ.pop(legacy_name, None)

    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = api_key
    os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
    os.environ["LANGSMITH_AGENT_ID"] = settings.langsmith_agent_id
    os.environ["LANGSMITH_AGENT_ENVIRONMENT"] = settings.langsmith_agent_environment
    os.environ["LANGSMITH_HIDE_INPUTS"] = "true"
    os.environ["LANGSMITH_HIDE_OUTPUTS"] = "true"
    if settings.langsmith_workspace_id:
        os.environ["LANGSMITH_WORKSPACE_ID"] = settings.langsmith_workspace_id

    return Client(
        api_url=settings.langsmith_endpoint,
        api_key=api_key,
        workspace_id=settings.langsmith_workspace_id,
        hide_inputs=True,
        hide_outputs=True,
    )


def build_graph(model: Any):
    tool_schemas = [tool.openai_schema() for tool in TOOLS.values()]

    def call_model(state: AgentState) -> dict[str, Any]:
        reply = model.chat(state["messages"], tool_schemas)
        update: dict[str, Any] = {
            "messages": [assistant_tool_message(reply)]
            if reply.tool_calls
            else [{"role": "assistant", "content": reply.text or ""}],
            "model_calls": state["model_calls"] + 1,
        }
        if not reply.tool_calls:
            update["answer"] = (reply.text or "").strip()
            update["stop_reason"] = "final"
        return update

    def run_tools(state: AgentState) -> dict[str, Any]:
        assistant_message = state["messages"][-1]
        tool_messages: list[dict[str, Any]] = []
        steps: list[Step] = []
        for call in assistant_message.get("tool_calls", []):
            function = call["function"]
            tool_call = ToolCall(
                call_id=call["id"],
                name=function["name"],
                raw_arguments=function.get("arguments", "{}"),
            )
            observation = dispatch(tool_call, TOOLS)
            steps.append(
                Step(
                    model_call=state["model_calls"],
                    tool=tool_call.name,
                    arguments=tool_call.raw_arguments,
                    observation=observation.text,
                    ok=observation.ok,
                    duration_ms=observation.duration_ms,
                    tokens=0,
                )
            )
            tool_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.call_id,
                    "content": observation.text,
                }
            )
        return {"messages": tool_messages, "tool_steps": steps}

    def finish_for_budget(state: AgentState) -> dict[str, Any]:
        event = BudgetExceededEvent(
            event="budget_exceeded",
            reason="max_model_calls",
            model_calls=state["model_calls"],
            limit=state["max_model_calls"],
        )
        return {
            "answer": build_fallback_response(state["tool_steps"]),
            "stop_reason": event.reason,
            "budget_event": {
                "event": event.event,
                "reason": event.reason,
                "model_calls": event.model_calls,
                "limit": event.limit,
            },
        }

    def route_after_model(state: AgentState) -> str:
        if state["messages"][-1].get("tool_calls"):
            return "tools"
        return "done"

    def route_after_tools(state: AgentState) -> str:
        if state["model_calls"] >= state["max_model_calls"]:
            return "budget"
        return "model"

    graph = StateGraph(AgentState)
    graph.add_node("model", call_model)
    graph.add_node("tools", run_tools)
    graph.add_node("budget_fallback", finish_for_budget)
    graph.add_edge(START, "model")
    graph.add_conditional_edges(
        "model",
        route_after_model,
        {"tools": "tools", "done": END},
    )
    graph.add_conditional_edges(
        "tools",
        route_after_tools,
        {"model": "model", "budget": "budget_fallback"},
    )
    graph.add_edge("budget_fallback", END)
    return graph.compile()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the Day 15 LangGraph support agent."
    )
    parser.add_argument("--goal", default=GOAL, help="User goal for the agent.")
    parser.add_argument(
        "--max-model-calls",
        type=int,
        default=None,
        help="Maximum model calls (default: 3 offline, 8 with --live).",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Use the configured OpenAI-compatible model instead of the offline demo.",
    )
    args = parser.parse_args()
    if args.max_model_calls is None:
        args.max_model_calls = 8 if args.live else 3
    if args.max_model_calls < 1:
        parser.error("--max-model-calls must be at least 1.")
    return args


def main() -> None:
    args = parse_args()
    model = create_live_model() if args.live else ScriptedChat()
    langsmith_client = configure_langsmith()
    graph = build_graph(model)
    thread_id = str(uuid.uuid4())
    initial_state: AgentState = {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": args.goal},
        ],
        "model_calls": 0,
        "max_model_calls": args.max_model_calls,
        "tool_steps": [],
        "stop_reason": "",
        "budget_event": None,
        "answer": "",
    }

    try:
        result = graph.invoke(
            initial_state,
            config={
                "run_name": "day15_langgraph_support_agent",
                "metadata": {
                    "thread_id": thread_id,
                    "app": "atlas-support-agent",
                },
                "recursion_limit": args.max_model_calls * 2 + 3,
            },
        )
    finally:
        langsmith_client.flush(timeout=10)

    print(f"Goal: {args.goal}")
    print(f"Model calls: {result['model_calls']}/{args.max_model_calls}")
    if result["tool_steps"]:
        print("\nTool results:")
        for step in result["tool_steps"]:
            status = "ok" if step.ok else "error"
            print(f"- {step.tool}: {step.observation} ({status})")
    print(f"\nstop_reason={result['stop_reason']}")
    if result["budget_event"] is not None:
        print(f"stop_event={result['budget_event']}")
    print(f"Answer: {result['answer']}")
    settings = GraphSettings()
    print(
        "LangSmith destination: "
        f"{settings.langsmith_agent_id}/{settings.langsmith_agent_environment}"
    )


if __name__ == "__main__":
    main()
