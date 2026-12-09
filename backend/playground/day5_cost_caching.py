"""Log ticket-summary costs and demonstrate exact-match caching and a budget cap."""

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pandas as pd
import tiktoken
from openai import OpenAI
from openai.types.chat import ChatCompletion
from pydantic import BaseModel

from day5_chat_roles import Settings, configured_api_key


PROJECT_ROOT = Path(__file__).resolve().parents[2]
COST_LOG = PROJECT_ROOT / "data" / "calls.jsonl"
PRICES = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4o": (2.50, 10.00),
}
TICKETS = [
    "VPN drops every 10 minutes since the 2.4 update. Priya in Finance can't finish month-end close.",
    "Payroll system shows the wrong bank account for 40 employees after yesterday's migration. Salaries run Friday.",
    "Printer on floor 3 (HP LaserJet M507) jams on every double-sided job.",
    "Customer Acme Ltd was charged twice for invoice INV-2207. They want a refund today.",
    "Outlook crashes when opening attachments larger than 10 MB. Happens to Rahul and two others.",
    "Das VPN bricht alle zehn Minuten ab, seit dem Update auf Version 2.4.",
    "New joiner Meera has no access to Jira or Confluence. Start date was Monday.",
    "The checkout page returns HTTP 500 for all users in the EU region. Revenue impact is ongoing.",
    "Teams calls freeze after 20 minutes on the Wi-Fi in building B.",
    "Please reset MFA for Arjun; he lost his phone.",
]


class CallLog(BaseModel):
    ts: datetime
    purpose: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    latency_ms: int
    attempts: int = 1
    ok: bool


def price_for(model: str) -> tuple[float, float]:
    matches = [name for name in PRICES if model.startswith(name)]
    if not matches:
        raise KeyError(f"No example price is configured for model {model!r}")
    return PRICES[max(matches, key=len)]


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    input_price, output_price = price_for(model)
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


def write_log(entry: CallLog, path: Path = COST_LOG) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as output:
        output.write(entry.model_dump_json() + "\n")


def log_response(
    response: ChatCompletion,
    started_at: float,
    *,
    purpose: str,
) -> None:
    usage = response.usage
    input_tokens = usage.prompt_tokens if usage is not None else None
    output_tokens = usage.completion_tokens if usage is not None else None
    amount = (
        cost_usd(response.model, input_tokens, output_tokens)
        if input_tokens is not None and output_tokens is not None
        else None
    )
    choice = response.choices[0]
    ok = (
        choice.finish_reason != "length"
        and choice.message.refusal is None
        and choice.message.content is not None
    )
    write_log(
        CallLog(
            ts=datetime.now(UTC),
            purpose=purpose,
            model=response.model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=amount,
            latency_ms=int((time.perf_counter() - started_at) * 1000),
            ok=ok,
        )
    )


def cache_key(
    model: str,
    messages: list[dict[str, str]],
    temperature: float,
    max_tokens: int,
) -> str:
    payload = json.dumps(
        {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def cached_complete(
    client: OpenAI,
    model: str,
    messages: list[dict[str, str]],
    *,
    purpose: str,
    cache: dict[str, str],
    temperature: float,
    max_tokens: int,
) -> str:
    key = cache_key(model, messages, temperature, max_tokens)
    if key in cache:
        return cache[key]

    started_at = time.perf_counter()
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    log_response(response, started_at, purpose=purpose)

    choice = response.choices[0]
    if choice.finish_reason == "length":
        raise RuntimeError("The model response reached its output-token limit")
    if choice.message.refusal:
        raise RuntimeError(f"The model refused the request: {choice.message.refusal}")
    if choice.message.content is None:
        raise RuntimeError("The model returned no text")

    cache[key] = choice.message.content
    return choice.message.content


class BudgetExceeded(RuntimeError):
    """Raised when a request's worst-case cost would exceed the configured cap."""


class Budget:
    def __init__(self, cap_usd: float) -> None:
        self.cap = cap_usd
        self.spent = 0.0

    def reserve(self, model: str, input_tokens: int, max_output_tokens: int) -> None:
        worst_case = cost_usd(model, input_tokens, max_output_tokens)
        if self.spent + worst_case > self.cap:
            raise BudgetExceeded(
                f"${self.spent:.6f} spent of ${self.cap:.6f}; "
                f"next call could cost ${worst_case:.6f}"
            )

    def charge(self, amount: float) -> None:
        self.spent += amount


def run_summaries(
    client: OpenAI,
    model: str,
    *,
    purpose: str,
    cache: dict[str, str],
) -> list[str]:
    summaries = []
    for ticket in TICKETS:
        messages = [{"role": "user", "content": f"One-line summary: {ticket}"}]
        summaries.append(
            cached_complete(
                client,
                model,
                messages,
                purpose=purpose,
                cache=cache,
                temperature=0,
                max_tokens=60,
            )
        )
    return summaries


def main() -> None:
    settings = Settings()
    key_setting = configured_api_key(settings)
    if key_setting is None:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env before running"
        )
    _, api_key = key_setting

    client = OpenAI(
        base_url=settings.llm_base_url,
        api_key=api_key,
        timeout=20.0,
        max_retries=2,
    )
    try:
        encoder = tiktoken.get_encoding("o200k_base")
        tiny_budget = Budget(cap_usd=0.0001)
        try:
            tiny_budget.reserve(
                settings.llm_model,
                input_tokens=len(encoder.encode(TICKETS[0])),
                max_output_tokens=400,
            )
        except BudgetExceeded as error:
            print("Budget refused:", error)
        else:
            raise RuntimeError("The tiny budget unexpectedly allowed the request")

        run_id = uuid4().hex[:12]
        cache: dict[str, str] = {}
        first_purpose = f"cache-run1-{run_id}"
        second_purpose = f"cache-run2-{run_id}"

        first_run = run_summaries(
            client,
            settings.llm_model,
            purpose=first_purpose,
            cache=cache,
        )
        print(f"First run: {len(first_run)} summaries")
        for summary in first_run:
            print(" ", summary)

        second_run = run_summaries(
            client,
            settings.llm_model,
            purpose=second_purpose,
            cache=cache,
        )
        print(f"Second run: {len(second_run)} cached summaries")
        print("The second run made no API calls.")

        logs = pd.read_json(COST_LOG, lines=True)
        first_run_logs = logs.loc[logs["purpose"].eq(first_purpose)]
        if len(first_run_logs) != len(TICKETS):
            raise RuntimeError(
                f"Expected {len(TICKETS)} logged first-run calls; found {len(first_run_logs)}"
            )
        if first_run_logs["cost_usd"].isna().any():
            raise RuntimeError("At least one first-run response had no token usage to price")

        print(
            f"JSONL cost log: {COST_LOG}\n"
            f"First-run total: ${first_run_logs['cost_usd'].sum():.6f}; "
            f"mean per call: ${first_run_logs['cost_usd'].mean():.7f}"
        )
        print(
            first_run_logs[
                ["input_tokens", "output_tokens", "cost_usd"]
            ].to_string(index=False)
        )
        print(f"Second-run logged API calls: {int(logs['purpose'].eq(second_purpose).sum())}")
    finally:
        client.close()


if __name__ == "__main__":
    main()
