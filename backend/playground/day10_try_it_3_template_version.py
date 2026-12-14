"""Render versioned, strict Jinja triage prompts and identify each version."""

import csv
import hashlib
import logging
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, UndefinedError

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "raw" / "tickets.csv"
TEMPLATE_FILES = {
    "v1": "triage/v1.j2",
    "v2": "triage/v2.j2",
    "v3": "triage/v3.j2",
}
TEMPLATE_FAMILIES = {
    "triage": TEMPLATE_FILES,
    "legacy": {"v1": "legacy/v1.j2", "v2": "legacy/v2.j2"},
}

env = Environment(
    loader=FileSystemLoader(TEMPLATE_DIR),
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=True,
)
logger = logging.getLogger(__name__)


def read_first_ticket(path: Path = DATA_PATH) -> tuple[str, str]:
    """Read the first ticket id and text from the shared ticket CSV."""
    with path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or not {"id", "text"}.issubset(reader.fieldnames):
            raise ValueError(f"{path} must contain 'id' and 'text' columns")

        row = next(reader, None)
        if row is None or not row.get("id") or not row.get("text"):
            raise ValueError(f"{path} does not contain a ticket with an id and text")
        return row["id"], row["text"]


def prompt(version: str, **variables: object) -> tuple[str, str]:
    """Render a triage prompt and return it with its version and source hash."""
    return prompt_for("triage", version, **variables)


def prompt_for(
    family: str, version: str, **variables: object
) -> tuple[str, str]:
    """Render a named prompt family and identify the exact template source."""
    try:
        template_name = TEMPLATE_FAMILIES[family][version]
    except KeyError as error:
        raise ValueError(
            f"Unknown prompt version {family}@{version}"
        ) from error

    template_path = TEMPLATE_DIR / template_name
    source_hash = hashlib.sha256(template_path.read_bytes()).hexdigest()[:8]
    rendered = env.get_template(template_name).render(**variables)
    prompt_id = f"{family}@{version}#{source_hash}"
    logger.info("Using prompt_id=%s", prompt_id)
    return rendered, prompt_id


COMPANY = "Acme"
LEVELS = [
    ("urgent", "work stopped for many people"),
    ("high", "one person or one task blocked, with no workaround"),
    ("medium", "degraded or annoying, but work continues"),
    ("low", "a question or a request"),
]
TEAMS = [
    ("network", "VPN, Wi-Fi, DNS, internet"),
    ("identity", "accounts, passwords, MFA, SSO, access rights"),
    ("hardware", "laptops, printers, monitors, peripherals"),
    ("software", "applications: Outlook, Excel, Teams, business apps"),
]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ticket_id, ticket_text = read_first_ticket()
    print(f"Using ticket {ticket_id}: {ticket_text}")
    variables = {
        "company": COMPANY,
        "levels": LEVELS,
        "teams": TEAMS,
        "ticket": ticket_text,
    }

    for version in ("v2", "v3"):
        rendered, prompt_id = prompt(version, **variables)
        print(f"\n{prompt_id}\n{rendered}")

    print("\nRendering without company (expected to fail):")
    missing_company = {key: value for key, value in variables.items() if key != "company"}
    try:
        prompt("v2", **missing_company)
    except UndefinedError as error:
        print(f"StrictUndefined caught the missing variable: {error}")


if __name__ == "__main__":
    main()
