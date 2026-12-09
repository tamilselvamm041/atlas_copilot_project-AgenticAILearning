"""Summarize 20 tickets with schema validation, one repair attempt, and cost logs."""

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pandas as pd
from openai import APIError, OpenAI
from openai.types.chat import ChatCompletion
from pydantic import BaseModel, ValidationError

from day5_chat_roles import Settings, configured_api_key
from day5_cost_caching import cost_usd
from day5_structured_summaries import SYSTEM, TicketSummary, to_format
from day5_token_budget import DEFAULT_TICKETS, create_sample_csv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
LAB_LOG = DATA_DIR / "lab5_calls.jsonl"
TICKET_LIMIT = 20
MAX_VALIDATION_RETRIES = 1


class LabCallLog(BaseModel):
    ts: datetime
    run_id: str
    ticket_id: str
    attempt: int
    model: str
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    latency_ms: int
    ok: bool
    error: str | None = None


def write_log(entry: LabCallLog, path: Path = LAB_LOG) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as output:
        output.write(entry.model_dump_json() + "\n")


def validation_error_summary(error: ValidationError) -> str:
    details = [
        f"{'.'.join(str(part) for part in item['loc'])}: {item['type']}"
        for item in error.errors(include_url=False)
    ]
    return "ValidationError: " + "; ".join(details)


def log_attempt(
    response: ChatCompletion | None,
    *,
    model: str,
    run_id: str,
    ticket_id: str,
    attempt: int,
    started_at: float,
    ok: bool,
    error: str | None,
    path: Path,
) -> None:
    usage = response.usage if response is not None else None
    input_tokens = usage.prompt_tokens if usage is not None else None
    output_tokens = usage.completion_tokens if usage is not None else None
    response_model = response.model if response is not None else model
    amount = (
        cost_usd(response_model, input_tokens, output_tokens)
        if input_tokens is not None and output_tokens is not None
        else None
    )
    write_log(
        LabCallLog(
            ts=datetime.now(UTC),
            run_id=run_id,
            ticket_id=ticket_id,
            attempt=attempt,
            model=response_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=amount,
            latency_ms=int((time.perf_counter() - started_at) * 1000),
            ok=ok,
            error=error,
        ),
        path,
    )


def summarize_ticket(
    client: OpenAI,
    model: str,
    ticket_id: str,
    text: str,
    *,
    run_id: str,
    log_path: Path = LAB_LOG,
) -> TicketSummary | None:
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": text},
    ]

    for attempt in range(1, MAX_VALIDATION_RETRIES + 2):
        response: ChatCompletion | None = None
        started_at = time.perf_counter()
        ok = False
        error_message: str | None = None
        try:
            response = client.chat.completions.create(
                model=model,
                temperature=0,
                max_tokens=400,
                messages=messages,
                response_format=to_format(TicketSummary),
            )
            choice = response.choices[0]
            if choice.finish_reason == "length":
                error_message = "TruncatedOutput"
                return None
            if choice.message.refusal:
                error_message = "ModelRefusal"
                return None

            raw_reply = choice.message.content or ""
            try:
                summary = TicketSummary.model_validate_json(raw_reply)
            except ValidationError as validation_error:
                error_message = validation_error_summary(validation_error)
                if attempt <= MAX_VALIDATION_RETRIES:
                    feedback = [
                        {
                            "loc": list(item["loc"]),
                            "type": item["type"],
                            "msg": item["msg"],
                        }
                        for item in validation_error.errors(include_url=False)
                    ]
                    messages = [
                        *messages,
                        {"role": "assistant", "content": raw_reply},
                        {
                            "role": "user",
                            "content": (
                                "The previous output failed schema validation: "
                                f"{json.dumps(feedback)}. Return only corrected JSON."
                            ),
                        },
                    ]
                else:
                    return None
            else:
                ok = True
                return summary
        except APIError as api_error:
            error_message = (
                f"{type(api_error).__name__}: {str(api_error)[:240]}"
            )
            return None
        finally:
            log_attempt(
                response,
                model=model,
                run_id=run_id,
                ticket_id=ticket_id,
                attempt=attempt,
                started_at=started_at,
                ok=ok,
                error=error_message,
                path=log_path,
            )

    return None


def load_tickets(path: Path = DEFAULT_TICKETS) -> pd.DataFrame:
    if not path.is_file():
        create_sample_csv(path)

    tickets = pd.read_csv(path, encoding="utf-8-sig")
    missing_columns = {"id", "text"} - set(tickets.columns)
    if missing_columns:
        raise ValueError(
            f"Ticket CSV is missing required columns: {', '.join(sorted(missing_columns))}"
        )
    if len(tickets) < TICKET_LIMIT:
        raise ValueError(
            f"Expected at least {TICKET_LIMIT} tickets in {path}, found {len(tickets)}"
        )

    selected = tickets.loc[:, ["id", "text"]].head(TICKET_LIMIT).copy()
    if selected.isna().any().any():
        raise ValueError(f"The first {TICKET_LIMIT} tickets contain missing id or text values")
    return selected


def build_report(tickets: pd.DataFrame, summaries: list[TicketSummary | None]) -> pd.DataFrame:
    rows = []
    for (_, ticket), summary in zip(tickets.iterrows(), summaries, strict=True):
        rows.append(
            {
                "id": ticket["id"],
                "text": ticket["text"],
                "severity": summary.severity if summary else None,
                "category": summary.category if summary else None,
                "entities": (
                    [entity.model_dump() for entity in summary.entities]
                    if summary
                    else None
                ),
                "summary": summary.summary if summary else None,
            }
        )
    return pd.DataFrame(rows)


def print_report(report: pd.DataFrame, logs: pd.DataFrame) -> None:
    print(f"\n{len(logs)} API call(s)")
    known_costs = logs["cost_usd"].dropna()
    if known_costs.empty:
        print("Cost unavailable: no call returned token usage.")
    else:
        print(
            f"Known cost total: ${known_costs.sum():.5f} USD · "
            f"${known_costs.mean():.6f} USD per metered call "
            f"({len(known_costs)}/{len(logs)} calls with usage) · "
            f"${known_costs.sum() / len(report):.6f} USD per ticket"
        )
    print(f"{int((~logs['ok']).sum())} failed call attempt(s)")
    print(f"{report['summary'].notna().sum()}/{len(report)} valid ticket summaries")

    first_attempts = logs.loc[logs["attempt"].eq(1)]
    if not first_attempts.empty:
        print(f"{first_attempts['ok'].mean():.0%} valid on the first attempt")
    print("Median latency by model:")
    print(logs.groupby("model")["latency_ms"].median().to_string())

    print("\nSeverity counts:")
    print(report["severity"].value_counts().to_string())
    print("\nHigh and critical tickets:")
    urgent = report.loc[
        report["severity"].isin(["critical", "high"]),
        ["id", "severity", "category", "text"],
    ]
    print(urgent.to_string(index=False) if not urgent.empty else "None")
    print("\nPer-call log:")
    print(
        logs[
            [
                "ticket_id",
                "attempt",
                "ok",
                "input_tokens",
                "output_tokens",
                "cost_usd",
                "error",
            ]
        ].to_string(index=False)
    )


def main() -> None:
    settings = Settings()
    key_setting = configured_api_key(settings)
    if key_setting is None:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env before running"
        )
    _, api_key = key_setting

    tickets = load_tickets()
    run_id = uuid4().hex
    client = OpenAI(
        base_url=settings.llm_base_url,
        api_key=api_key,
        timeout=20.0,
        max_retries=2,
    )
    try:
        summaries = []
        for ticket in tickets.to_dict(orient="records"):
            result = summarize_ticket(
                client,
                settings.llm_model,
                str(ticket["id"]),
                str(ticket["text"]),
                run_id=run_id,
            )
            summaries.append(result)
            if result is None:
                print(f"Ticket {ticket['id']}: summary failed; see {LAB_LOG}")

        report = build_report(tickets, summaries)
        print("Ticket summaries:")
        print(
            report[["id", "severity", "category", "entities", "summary"]]
            .head(8)
            .to_string(index=False)
        )

        all_logs = pd.read_json(LAB_LOG, lines=True)
        run_logs = all_logs.loc[all_logs["run_id"].eq(run_id)].copy()
        print_report(report, run_logs)
        print(f"\nAppended per-call records to {LAB_LOG}")
    finally:
        client.close()


if __name__ == "__main__":
    main()
