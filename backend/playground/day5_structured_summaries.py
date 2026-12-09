"""Compare schema-constrained ticket summaries with prompted JSON."""

from dataclasses import dataclass
from typing import Literal

from openai import OpenAI
from openai.types.chat import ChatCompletion
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from day5_chat_roles import Settings, configured_api_key


SYSTEM = (
    "You summarise IT support tickets for triage. Be factual; use only what the ticket says. "
    "critical = many users or revenue blocked now; high = one team blocked or a deadline at risk; "
    "medium = degraded but workable; low = requests and questions."
)
TICKETS = [
    "VPN drops every 10 minutes since the 2.4 update. Priya in Finance can't finish month-end close.",
    "Payroll system shows the wrong bank account for 40 employees after yesterday's migration. Salaries run Friday.",
    "Printer on floor 3 (HP LaserJet M507) jams on every double-sided job.",
    "Customer Acme Ltd was charged twice for invoice INV-2207. They want a refund today.",
    "Outlook crashes when opening attachments larger than 10 MB. Happens to Rahul and two others.",
]


class Entity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["person", "product", "system", "customer"]
    value: str


class TicketSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Literal["low", "medium", "high", "critical"]
    category: Literal["access", "network", "billing", "bug", "other"]
    entities: list[Entity]
    summary: str = Field(description="One or two plain sentences")


class TruncatedOutput(RuntimeError):
    """Raised when a completion stops at its output-token limit."""


@dataclass
class ValidationFailure:
    ticket: str
    error: ValidationError
    raw_reply: str


def to_format(schema: type[BaseModel]) -> dict[str, object]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": schema.__name__.lower(),
            "strict": True,
            "schema": schema.model_json_schema(),
        },
    }


def completion_text(response: ChatCompletion) -> str:
    choice = response.choices[0]
    if choice.finish_reason == "length":
        completion_tokens = (
            response.usage.completion_tokens if response.usage is not None else "unknown"
        )
        raise TruncatedOutput(f"reply reached the token limit ({completion_tokens})")
    if choice.message.refusal:
        raise RuntimeError(f"model refused: {choice.message.refusal}")
    if choice.message.content is None:
        raise RuntimeError("model returned no text")
    return choice.message.content


def summarise(
    client: OpenAI,
    model: str,
    ticket: str,
    failures: list[ValidationFailure],
) -> TicketSummary | None:
    response = client.chat.completions.create(
        model=model,
        temperature=0,
        max_tokens=400,
        messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": ticket},
        ],
        response_format=to_format(TicketSummary),
    )
    raw_reply = completion_text(response)
    try:
        return TicketSummary.model_validate_json(raw_reply)
    except ValidationError as error:
        failures.append(
            ValidationFailure(ticket=ticket, error=error, raw_reply=raw_reply)
        )
        return None


def summarise_without_response_format(
    client: OpenAI,
    model: str,
    ticket: str,
) -> str:
    response = client.chat.completions.create(
        model=model,
        temperature=0,
        max_tokens=400,
        messages=[
            {
                "role": "system",
                "content": SYSTEM + " Reply in JSON with severity, category, entities, summary.",
            },
            {"role": "user", "content": ticket},
        ],
    )
    return completion_text(response)


def print_failures(label: str, failures: list[ValidationFailure]) -> None:
    print(f"{label}: {len(failures)}/{len(TICKETS)} validation failure(s)")
    for index, failure in enumerate(failures, start=1):
        error_types = [item["type"] for item in failure.error.errors()]
        print(f"  failure {index}: {error_types}")
        print(f"  raw reply: {failure.raw_reply[:160]!r}")


def main() -> None:
    schema = TicketSummary.model_json_schema()
    print("severity enum:", schema["properties"]["severity"]["enum"])
    print("category enum:", schema["properties"]["category"]["enum"])
    print(
        "entity kind enum:",
        schema["$defs"]["Entity"]["properties"]["kind"]["enum"],
    )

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
        structured_failures: list[ValidationFailure] = []
        summaries = []
        for ticket in TICKETS:
            try:
                summary = summarise(client, settings.llm_model, ticket, structured_failures)
            except TruncatedOutput as error:
                print(f"structured reply truncated: {error}")
                continue
            if summary is not None:
                summaries.append(summary)

        print(f"Schema-constrained summaries: {len(summaries)}/{len(TICKETS)}")
        for summary in summaries:
            print(summary.model_dump_json())
        print_failures("With response_format", structured_failures)

        unstructured_failures: list[ValidationFailure] = []
        for ticket in TICKETS:
            raw_reply = summarise_without_response_format(
                client,
                settings.llm_model,
                ticket,
            )
            try:
                TicketSummary.model_validate_json(raw_reply)
            except ValidationError as error:
                unstructured_failures.append(
                    ValidationFailure(ticket=ticket, error=error, raw_reply=raw_reply)
                )
        print_failures("Without response_format", unstructured_failures)
    finally:
        client.close()


if __name__ == "__main__":
    main()
