"""Measure prompt parts and fit recent chat history within a token budget."""

import argparse
from collections.abc import Sequence
from pathlib import Path

import tiktoken
from day5_chat_roles import Settings, configured_api_key
from day10_try_it_3_template_version import (
    DATA_PATH,
    LEVELS,
    TEAMS,
    prompt,
    read_first_ticket,
)
from openai import OpenAI

TOKEN_ENCODING = "o200k_base"
HISTORY_BUDGET = 300
TEMPLATE_TOKEN_LIMIT = 400
ENCODING = tiktoken.get_encoding(TOKEN_ENCODING)


def count_tokens(text: str) -> int:
    return len(ENCODING.encode(text))


def fit_history(turns: list[dict[str, str]], budget: int) -> list[dict[str, str]]:
    """Keep the newest complete turns that fit, preserving chronological order."""
    if budget < 0:
        raise ValueError("budget must be non-negative")

    kept: list[dict[str, str]] = []
    used = 0
    for turn in reversed(turns):
        content = turn.get("content")
        if not isinstance(content, str):
            raise TypeError("each turn must have string content")
        turn_tokens = count_tokens(content) + 4
        if used + turn_tokens > budget:
            break
        kept.append(turn)
        used += turn_tokens
    return kept[::-1]


def history_token_count(turns: Sequence[dict[str, str]]) -> int:
    return sum(count_tokens(turn["content"]) + 4 for turn in turns)


def split_prompt_parts(rendered: str, ticket: str) -> dict[str, str]:
    """Split the example-bearing prompt into instructions, examples, and ticket."""
    examples_start = rendered.find("Examples:")
    examples_end = rendered.find("\n\nClassify the ticket", examples_start)
    ticket_marker = f"<ticket>{ticket}</ticket>"
    ticket_start = rendered.find(ticket_marker)
    if examples_start < 0 or examples_end < 0 or ticket_start < 0:
        raise ValueError("Rendered prompt does not match the expected triage template")

    examples = rendered[examples_start:examples_end]
    instructions = (
        rendered[:examples_start]
        + rendered[examples_end:ticket_start]
        + rendered[ticket_start + len(ticket_marker):]
    )
    return {
        "instructions": instructions,
        "examples": examples,
        "ticket": ticket,
    }


def sample_chat() -> list[dict[str, str]]:
    exchanges = [
        ("My VPN disconnects during calls.", "Check whether the VPN client is current."),
        ("It is current, and Wi-Fi is stable.", "Please note the time of the next disconnect."),
        ("It happened again at 10:15.", "I will include that timestamp in the incident."),
        ("Only my laptop seems affected.", "That helps narrow down the affected device."),
        ("The error says tunnel connection lost.", "I will route this to the network team."),
        ("Can I keep working while this is checked?", "Use the approved wired connection if available."),
        ("I can connect by cable.", "Thanks; I will record that workaround."),
        ("The connection has stayed up for an hour.", "I will keep the ticket open for monitoring."),
        ("It dropped again after reconnecting.", "I will add the latest event to the ticket."),
        ("The client log is ready.", "Please attach it through the support portal."),
        ("I uploaded the log.", "The support team can now review the diagnostic details."),
        ("The issue started after yesterday's update.", "I will include the update timing in the report."),
        ("No one else on my team reported it.", "I will note that the impact appears isolated."),
        ("I restarted the laptop already.", "Thanks; I will include the restart in the steps tried."),
        ("The VPN is connected at the moment.", "I will continue monitoring for another drop."),
    ]
    return [
        {"role": role, "content": content}
        for exchange in exchanges
        for role, content in zip(("user", "assistant"), exchange)
    ]


def compare_with_api(rendered: str) -> int:
    settings = Settings()
    key_setting = configured_api_key(settings)
    if key_setting is None:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env to make a real call"
        )

    key_name, api_key = key_setting
    print(f"Using API key from {key_name} (value hidden)")
    client = OpenAI(
        base_url=settings.llm_base_url,
        api_key=api_key,
        timeout=20.0,
        max_retries=2,
    )
    try:
        response = client.chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": rendered}],
            max_tokens=50,
            temperature=0,
        )
    finally:
        client.close()

    if response.usage is None:
        raise RuntimeError("The API response did not include token usage")
    return response.usage.prompt_tokens


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Measure prompt tokens and fit recent chat history."
    )
    parser.add_argument(
        "--ticket-csv",
        type=Path,
        default=DATA_PATH,
        help="ticket CSV (default: shared data/raw/tickets.csv)",
    )
    parser.add_argument(
        "--history-budget",
        type=int,
        default=HISTORY_BUDGET,
        help=f"maximum history tokens (default: {HISTORY_BUDGET})",
    )
    parser.add_argument(
        "--call-api",
        action="store_true",
        help="make a billable OpenAI-compatible API call to compare input_tokens",
    )
    args = parser.parse_args(argv)

    ticket_path = args.ticket_csv
    if not ticket_path.is_absolute():
        ticket_path = ticket_path.resolve()
    ticket_id, ticket_text = read_first_ticket(ticket_path)
    rendered, prompt_id = prompt(
        "v3",
        company="Acme",
        levels=LEVELS,
        teams=TEAMS,
        ticket=ticket_text,
    )
    parts = split_prompt_parts(rendered, ticket_text)
    counts = {name: count_tokens(text) for name, text in parts.items()}
    estimate = sum(counts.values())

    print(f"Ticket {ticket_id} · {prompt_id} · {TOKEN_ENCODING}")
    for name, token_count in counts.items():
        print(f"{name}: {token_count} tokens")
    print(f"Estimated content tokens: {estimate}")

    if args.call_api:
        actual = compare_with_api(rendered)
        print(f"API input_tokens: {actual} (difference: {actual - estimate})")
    else:
        print("API comparison skipped; pass --call-api to make a real request.")

    turns = sample_chat()
    kept = fit_history(turns, args.history_budget)
    used = history_token_count(kept)
    print(
        f"History: kept {len(kept)} of {len(turns)} turns "
        f"({used}/{args.history_budget} tokens)"
    )
    if kept:
        print(f"Oldest kept: {kept[0]['content']}")
        print(f"Newest kept: {kept[-1]['content']}")


if __name__ == "__main__":
    main()
