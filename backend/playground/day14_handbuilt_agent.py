"""Day 14: a hand-built tool-calling agent with an explicit step budget."""

from __future__ import annotations

import argparse
import ast
import json
import operator
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]
GOAL = (
    "T-1042: the VPN drops every 10 minutes. What fix does the knowledge base "
    "recommend, and how many SLA minutes remain?"
)

KB = [
    {
        "id": "vpn-ike-rekey",
        "title": "VPN drops every 10 minutes",
        "text": (
            "The IKE rekey runs every 10 minutes and fails when the home router "
            "blocks it. Allow UDP 500 and 4500 on the home router."
        ),
    },
    {
        "id": "vpn-mtu",
        "title": "VPN slow or freezing on home Wi-Fi",
        "text": "Lower the VPN adapter MTU to 1400. If pages still freeze, try 1380.",
    },
    {
        "id": "sla-policy",
        "title": "Support SLA targets",
        "text": (
            "Resolution SLA from ticket opening: P1 4 hours, P2 8 hours, "
            "P3 24 hours. The clock pauses while waiting on the customer."
        ),
    },
    {
        "id": "pwd-reset",
        "title": "Reset your password",
        "text": "Use the self-service portal. Reset links expire after 15 minutes.",
    },
    {
        "id": "mfa-reset",
        "title": "Lost MFA device",
        "text": (
            "Raise a P2 ticket; the service desk verifies identity by video call "
            "before resetting MFA."
        ),
    },
    {
        "id": "printer-offline",
        "title": "Printer shows offline",
        "text": "Power-cycle the printer, then remove and re-add it under Printers and scanners.",
    },
    {
        "id": "wifi-vs-vpn",
        "title": "Is it Wi-Fi or VPN?",
        "text": (
            "If other sites load with the VPN off, the Wi-Fi is fine and the "
            "problem is the VPN tunnel."
        ),
    },
]

TICKETS = {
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

STOP_WORDS = {
    "a",
    "an",
    "the",
    "is",
    "are",
    "to",
    "for",
    "of",
    "on",
    "in",
    "my",
    "and",
    "or",
    "how",
    "what",
    "why",
    "do",
    "does",
    "i",
    "it",
    "with",
    "by",
    "at",
    "be",
    "can",
}
ARITHMETIC_OPERATORS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
UNARY_OPERATORS: dict[type[ast.unaryop], Callable[[Any], Any]] = {
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        extra="ignore",
    )

    atlas_llm_api_key: str | None = Field(
        default=None, validation_alias="ATLAS_LLM_API_KEY"
    )
    openai_api_key: str | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    llm_model: str = Field(default="gpt-4o-mini", validation_alias="ATLAS_LLM_MODEL")
    llm_base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias="ATLAS_LLM_BASE_URL",
    )


class SearchKB(BaseModel):
    """Find relevant how-to or policy articles. Use lookup_tickets for ticket data."""

    query: str = Field(
        min_length=3, description="What to look for in the knowledge base"
    )
    k: int = Field(default=3, ge=1, le=5)


class LookupTickets(BaseModel):
    """Fetch one ticket when the user gives its ticket ID."""

    ticket_id: str = Field(pattern=r"^T-\d{3,6}$", description="For example T-1042")


class Calculator(BaseModel):
    """Calculate an arithmetic expression using +, -, *, /, %, and **."""

    expression: str = Field(max_length=100)


class ToolError(Exception):
    """Expected, user-correctable error raised by a tool."""


@dataclass(frozen=True)
class Tool:
    name: str
    args_model: type[BaseModel]
    description: str
    function: Callable[[BaseModel], str]

    def openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.args_model.model_json_schema(),
            },
        }


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    raw_arguments: str


@dataclass(frozen=True)
class ModelReply:
    text: str | None
    tool_calls: list[ToolCall]
    tokens: int


@dataclass
class Observation:
    ok: bool
    text: str
    duration_ms: int = 0


@dataclass
class Step:
    model_call: int
    tool: str
    arguments: str
    observation: str
    ok: bool
    duration_ms: int
    tokens: int


@dataclass
class AgentRun:
    goal: str
    steps: list[Step] = field(default_factory=list)
    model_calls: int = 0
    tokens: int = 0
    stop_reason: str | None = None
    answer: str = ""
    budget_event: BudgetExceededEvent | None = None
    started_at: float = field(default_factory=time.monotonic)

    def finish(self, answer: str | None) -> None:
        self.answer = (answer or "").strip()
        self.stop_reason = "final"

    def stop_for_budget(self, event: BudgetExceededEvent) -> None:
        self.budget_event = event
        self.stop_reason = event.reason
        self.answer = build_fallback_response(self.steps)


@dataclass(frozen=True)
class BudgetExceededEvent:
    event: str
    reason: str
    model_calls: int
    limit: int


@dataclass(frozen=True)
class Budget:
    max_steps: int = 3

    def exceeded(self, run: AgentRun) -> str | None:
        return "max_steps" if run.model_calls >= self.max_steps else None


def build_fallback_response(steps: list[Step]) -> str:
    findings: list[str] = []
    labels = {
        "search_kb": "Knowledge-base result",
        "lookup_tickets": "Ticket details",
        "calculator": "Calculation result",
    }
    for step in steps:
        if step.ok:
            findings.append(f"- {labels.get(step.tool, step.tool)}: {step.observation}")
    if not findings:
        return (
            "I couldn't complete the request within the model-call budget and "
            "didn't retrieve supporting information. Please try again."
        )
    return (
        "I couldn't compose a complete answer before the model-call budget was "
        "exceeded. Here is a fallback based only on completed tool results:\n"
        + "\n".join(findings)
    )


def search_kb(args: SearchKB) -> str:
    query_terms = {
        token
        for token in re.findall(r"[a-z0-9-]+", args.query.casefold())
        if token not in STOP_WORDS
    }
    scored: list[tuple[int, dict[str, str]]] = []
    for article in KB:
        title_terms = set(re.findall(r"[a-z0-9-]+", article["title"].casefold()))
        text_terms = set(re.findall(r"[a-z0-9-]+", article["text"].casefold()))
        score = 2 * len(query_terms & title_terms) + len(query_terms & text_terms)
        if score:
            scored.append((score, article))
    scored.sort(key=lambda result: result[0], reverse=True)
    if not scored:
        return "No matching knowledge-base articles."
    return "\n".join(
        f"[{rank}] {article['id']}: {article['title']}. {article['text']}"
        for rank, (_, article) in enumerate(scored[: args.k], start=1)
    )


def lookup_tickets(args: LookupTickets) -> str:
    ticket = TICKETS.get(args.ticket_id)
    if ticket is None:
        raise ToolError(f"No ticket {args.ticket_id}; check the ticket ID.")
    return (
        f"{args.ticket_id} | {ticket['status']} | {ticket['priority']} | "
        f"{ticket['title']} | opened {ticket['opened_min_ago']} minutes ago | "
        f"SLA {ticket['sla_h']} hours"
    )


def safe_calculate(expression: str) -> int | float:
    if not expression.strip():
        raise ToolError("Enter an arithmetic expression.")
    try:
        parsed = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ToolError("Use arithmetic only: +, -, *, /, %, **.") from exc

    def evaluate(node: ast.AST) -> int | float:
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.UnaryOp) and type(node.op) in UNARY_OPERATORS:
            return UNARY_OPERATORS[type(node.op)](evaluate(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in ARITHMETIC_OPERATORS:
            left = evaluate(node.left)
            right = evaluate(node.right)
            if isinstance(node.op, ast.Pow) and (abs(right) > 100 or abs(left) > 1e6):
                raise ToolError("Exponentiation is too large.")
            if isinstance(node.op, (ast.Div, ast.Mod)) and right == 0:
                raise ToolError("Division by zero.")
            try:
                result = ARITHMETIC_OPERATORS[type(node.op)](left, right)
            except (OverflowError, ZeroDivisionError) as exc:
                raise ToolError("The arithmetic expression is out of range.") from exc
            if isinstance(result, complex) or abs(result) > 1e15:
                raise ToolError("The arithmetic result is out of range.")
            return result
        raise ToolError("Only numeric arithmetic is allowed.")

    result = evaluate(parsed)
    return int(result) if float(result).is_integer() else round(result, 6)


def calculate(args: Calculator) -> str:
    return str(safe_calculate(args.expression))


TOOLS = {
    tool.name: tool
    for tool in (
        Tool(
            "search_kb",
            SearchKB,
            SearchKB.__doc__ or "",
            lambda args: search_kb(args),  # type: ignore[arg-type]
        ),
        Tool(
            "calculator",
            Calculator,
            Calculator.__doc__ or "",
            lambda args: calculate(args),  # type: ignore[arg-type]
        ),
        Tool(
            "lookup_tickets",
            LookupTickets,
            LookupTickets.__doc__ or "",
            lambda args: lookup_tickets(args),  # type: ignore[arg-type]
        ),
    )
}

SYSTEM_PROMPT = (
    "You are a careful IT help-desk agent. Use search_kb for support guidance, "
    "lookup_tickets for ticket status and SLA details, and calculator for all "
    "arithmetic. Never guess ticket details. Cite KB results by their [n] marker. "
    "When you have enough evidence, answer concisely."
)


class OpenAIChat:
    """Small adapter around the OpenAI Chat Completions tool-calling interface."""

    def __init__(self, client: OpenAI, model: str) -> None:
        self.client = client
        self.model = model

    def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ModelReply:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            tools=tools,
            temperature=0,
        )
        message = response.choices[0].message
        tool_calls = [
            ToolCall(
                call_id=call.id,
                name=call.function.name,
                raw_arguments=call.function.arguments,
            )
            for call in message.tool_calls or []
        ]
        usage = response.usage
        token_count = (
            usage.prompt_tokens + usage.completion_tokens if usage is not None else 0
        )
        return ModelReply(message.content, tool_calls, token_count)


class ScriptedChat:
    """Offline model adapter that deliberately consumes the step budget."""

    def __init__(self) -> None:
        self.calls = 0

    def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ModelReply:
        del messages, tools
        scripted_calls = [
            ("search_kb", {"query": "VPN drops every 10 minutes"}),
            ("lookup_tickets", {"ticket_id": "T-1042"}),
            ("calculator", {"expression": "8*60-200"}),
        ]
        name, arguments = scripted_calls[min(self.calls, len(scripted_calls) - 1)]
        self.calls += 1
        return ModelReply(
            text=None,
            tool_calls=[
                ToolCall(
                    call_id=f"demo-call-{self.calls}",
                    name=name,
                    raw_arguments=json.dumps(arguments),
                )
            ],
            tokens=120 + 40 * self.calls,
        )


def dispatch(call: ToolCall, tools: dict[str, Tool]) -> Observation:
    started = time.monotonic()
    tool = tools.get(call.name)
    if tool is None:
        return Observation(
            False,
            f"Unknown tool {call.name!r}. Available tools: {', '.join(tools)}.",
            round((time.monotonic() - started) * 1000),
        )
    try:
        arguments = tool.args_model.model_validate_json(call.raw_arguments or "{}")
        observation = tool.function(arguments)
        return Observation(
            True, observation, round((time.monotonic() - started) * 1000)
        )
    except ValidationError as exc:
        messages = "; ".join(
            f"{'.'.join(map(str, error['loc']))}: {error['msg']}"
            for error in exc.errors()[:3]
        )
        return Observation(
            False,
            f"Invalid arguments: {messages}",
            round((time.monotonic() - started) * 1000),
        )
    except ToolError as exc:
        return Observation(False, str(exc), round((time.monotonic() - started) * 1000))


def assistant_tool_message(reply: ModelReply) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": reply.text,
        "tool_calls": [
            {
                "id": call.call_id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": call.raw_arguments,
                },
            }
            for call in reply.tool_calls
        ],
    }


def run_agent(
    goal: str,
    model: Any,
    budget: Budget,
    tools: dict[str, Tool] = TOOLS,
) -> AgentRun:
    run = AgentRun(goal=goal)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": goal},
    ]
    schemas = [tool.openai_schema() for tool in tools.values()]

    while True:
        stop_reason = budget.exceeded(run)
        if stop_reason is not None:
            run.stop_for_budget(
                BudgetExceededEvent(
                    event="budget_exceeded",
                    reason=stop_reason,
                    model_calls=run.model_calls,
                    limit=budget.max_steps,
                )
            )
            break
        reply = model.chat(messages, schemas)
        run.model_calls += 1
        run.tokens += reply.tokens
        if not reply.tool_calls:
            run.finish(reply.text)
            break

        messages.append(assistant_tool_message(reply))
        for call in reply.tool_calls:
            observation = dispatch(call, tools)
            run.steps.append(
                Step(
                    model_call=run.model_calls,
                    tool=call.name,
                    arguments=call.raw_arguments,
                    observation=observation.text,
                    ok=observation.ok,
                    duration_ms=observation.duration_ms,
                    tokens=reply.tokens,
                )
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.call_id,
                    "content": observation.text,
                }
            )

    return run


def print_run(run: AgentRun, budget: Budget) -> None:
    print(f"Goal: {run.goal}")
    print(f"Tool loop ran {run.model_calls}/{budget.max_steps} model calls.")
    if run.steps:
        print("\nDecision log:")
        for step in run.steps:
            status = "ok" if step.ok else "error"
            print(
                f"  call {step.model_call}: {step.tool}({step.arguments}) "
                f"-> {status} [{step.duration_ms} ms]"
            )
            print(f"    {step.observation}")
    print(f"\nstop_reason={run.stop_reason}")
    if run.budget_event is not None:
        print(
            f"stop_event={run.budget_event.event} "
            f"reason={run.budget_event.reason} "
            f"model_calls={run.budget_event.model_calls} "
            f"limit={run.budget_event.limit}"
        )
    print(f"Tokens reported: {run.tokens}")
    print(f"Elapsed: {time.monotonic() - run.started_at:.3f}s")
    print(f"Answer/status: {run.answer}")


def create_live_model() -> OpenAIChat:
    settings = Settings()
    api_key = next(
        (
            value.strip()
            for value in (settings.atlas_llm_api_key, settings.openai_api_key)
            if value and value.strip()
        ),
        None,
    )
    if api_key is None:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env to use --live."
        )
    client = OpenAI(api_key=api_key, base_url=settings.llm_base_url)
    return OpenAIChat(client, settings.llm_model)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a hand-built tool agent and inspect its explicit stop reason."
    )
    parser.add_argument(
        "--goal",
        default=GOAL,
        help="User goal for the agent.",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=3,
        help="Maximum number of model calls; the offline demo reaches this limit.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Use OpenAI Chat Completions instead of the deterministic offline demo.",
    )
    args = parser.parse_args()
    if args.max_steps < 1:
        parser.error("--max-steps must be at least 1.")
    return args


def main() -> None:
    args = parse_args()
    model = create_live_model() if args.live else ScriptedChat()
    if not args.live:
        print("Offline scripted demo (no model API calls). Use --live for OpenAI.")
    run = run_agent(args.goal, model, Budget(max_steps=args.max_steps))
    print_run(run, Budget(max_steps=args.max_steps))


if __name__ == "__main__":
    main()
