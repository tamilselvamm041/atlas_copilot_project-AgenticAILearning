"""Count ticket tokens and estimate how many fit in an input-token budget."""

import argparse
import csv
import math
from pathlib import Path

import tiktoken
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TICKETS = PROJECT_ROOT / "data" / "raw" / "tickets.csv"
TOKEN_ENCODING = "o200k_base"
INPUT_BUDGET = 8_000 - 500

SAMPLE_TICKETS = [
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
    "Billing dashboard shows last month's figures instead of this month's for customer Globex.",
    "SSO login loops back to the login page in Chrome but works in Firefox.",
    "Laptop battery swells on Dell Latitude 7420, asset LT-4471. User reports it is hot.",
    "Export to CSV in the reporting tool cuts off after 10,000 rows.",
    "All production databases are unreachable. Incident declared. Every customer is affected.",
    "Request to add the marketing team to the shared drive 'Campaigns 2026'.",
    "Customer Initech reports that invoices are emailed with a blank PDF attachment.",
    "Password reset emails arrive after 30 minutes instead of instantly.",
    "Zoom room in Mumbai office has no audio from the ceiling mics.",
    "API rate limit errors (429) from the payments provider since 09:00; orders are queuing.",
    "Can someone explain how to book annual leave in the new HR portal?",
    "Antivirus flags our internal build tool as malware and deletes it on developer laptops.",
    "Wi-Fi guest network password needs changing for the quarterly rotation.",
    "The mobile app crashes on Android 15 when the user taps 'Pay now'.",
    "Customer Umbrella Corp cannot download their contract from the portal: 403 Forbidden.",
    "Shared calendar for the support rota stopped syncing to phones.",
    "Disk space on build server BLD-02 is at 98%; nightly builds failed.",
    "Need a licence for Adobe Acrobat Pro for Sanjay in Legal.",
    "Report emails from the BI tool go to spam for all external recipients.",
    "Office door badge readers on floor 5 reject every card since this morning.",
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_prefix="ATLAS_",
    )

    llm_api_key: SecretStr | None = None
    llm_model: str = "gpt-4o-mini"


def create_sample_csv(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["id", "text"])
        writer.writerows(
            (1001 + index, ticket) for index, ticket in enumerate(SAMPLE_TICKETS)
        )


def read_ticket_texts(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        if reader.fieldnames is None or "text" not in reader.fieldnames:
            raise ValueError(f"{path} must have a 'text' CSV column")
        texts = []
        for line_number, row in enumerate(reader, start=2):
            text = row.get("text")
            if text is None:
                raise ValueError(f"{path} has no text value on line {line_number}")
            texts.append(text)

    if not texts:
        raise ValueError(f"{path} contains no tickets")
    return texts


def print_sample_token_rates(encoding: tiktoken.Encoding) -> None:
    examples = [
        (
            "ticket",
            "VPN drops every 10 minutes since the 2.4 update",
        ),
        (
            "JSON",
            '{"severity": "high", "category": "network"}',
        ),
        (
            "German",
            "Das VPN bricht alle zehn Minuten ab",
        ),
    ]
    for label, text in examples:
        token_count = len(encoding.encode(text))
        rate = token_count / len(text)
        print(f"{label}: {token_count} tokens / {len(text)} characters = {rate:.2f} tokens/character")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Tokenize sample text and estimate ticket capacity."
    )
    parser.add_argument(
        "--tickets",
        type=Path,
        default=DEFAULT_TICKETS,
        help="ticket CSV (default: data/raw/tickets.csv)",
    )
    args = parser.parse_args(argv)
    tickets_path = args.tickets
    if not tickets_path.is_absolute():
        tickets_path = PROJECT_ROOT / tickets_path
    tickets_path = tickets_path.resolve()

    if not tickets_path.exists():
        if tickets_path != DEFAULT_TICKETS:
            raise FileNotFoundError(f"Ticket CSV not found: {tickets_path}")
        create_sample_csv(tickets_path)
        print(f"Created the Day 5 sample ticket CSV: {tickets_path}")

    settings = Settings()
    key_is_configured = bool(
        settings.llm_api_key
        and settings.llm_api_key.get_secret_value().strip()
    )
    print(f"OpenAI API key loaded from .env: {'yes' if key_is_configured else 'no'}")
    print("The tokenizer runs locally; no OpenAI API request is made.")

    encoding = tiktoken.get_encoding(TOKEN_ENCODING)
    print(f"Tokenizer: {TOKEN_ENCODING} (configured model: {settings.llm_model})")
    print_sample_token_rates(encoding)

    ticket_texts = read_ticket_texts(tickets_path)
    token_counts = [len(encoding.encode(text)) for text in ticket_texts]
    mean_tokens = sum(token_counts) / len(token_counts)
    tickets_that_fit = math.floor(INPUT_BUDGET / mean_tokens)
    print(f"Mean tokens per ticket: {mean_tokens:.1f}")
    print(f"Input budget: {INPUT_BUDGET:,} tokens (8,000 total - 500 reply reserve)")
    print(f"Tickets that fit at the mean: {tickets_that_fit}")


if __name__ == "__main__":
    main()
