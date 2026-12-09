"""Generate the sample source files used by the Day 3 data-plumbing notebook."""

import argparse
import csv
import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

ARTICLES = {
    "vpn-setup": (
        "it-ops",
        ["vpn", "network"],
        ["Before you start", "Install the client", "Troubleshooting"],
    ),
    "password-reset": (
        "service-desk",
        ["identity", "sso"],
        ["Self-service reset", "Locked accounts"],
    ),
    "expense-claims": (
        "finance",
        ["expenses"],
        ["What you can claim", "Deadlines", "Receipts"],
    ),
}
PRIORITY_VARIANTS = [
    "high", "High", " HIGH ", "hi", "urgent", "medium",
    "Medium", "med", "low", "Low", " low",
]
CATEGORIES = ["network", "identity", "hardware", "billing", "software"]
TAGS = [
    "vpn", "wifi", "sso", "mfa", "laptop", "printer",
    "invoice", "refund", "outlook", "teams",
]
TITLES = [
    "VPN drops every hour",
    "Cannot reset password",
    "Laptop fan noise",
    "Invoice mismatch",
    "Teams crashes on start",
    "Printer offline",
    "MFA code not arriving",
    "Refund not received",
]
FIELDS = [
    "id", "title", "priority", "category", "created_at",
    "closed_at", "customer_id", "tags",
]


def _format_date(value: datetime, rng: random.Random) -> str:
    formats = (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%d",
        "%Y/%m/%d %H:%M",
    )
    return value.strftime(rng.choice(formats))


def generate_data(data_dir: Path, seed: int = 7) -> list[Path]:
    """Create the notebook's synthetic input files under ``data_dir``."""
    rng = random.Random(seed)
    kb_dir = data_dir / "kb"
    clean_dir = data_dir / "clean"
    kb_dir.mkdir(parents=True, exist_ok=True)
    clean_dir.mkdir(parents=True, exist_ok=True)

    generated: list[Path] = []
    notes_path = clean_dir / "notes.txt"
    notes_path.write_text("ok\n", encoding="utf-8", newline="\n")
    generated.append(notes_path)

    for slug, (owner, tags, sections) in ARTICLES.items():
        body = "\n\n".join(
            f"## {heading}\n"
            f"{heading} for {slug.replace('-', ' ')}: follow the steps in "
            f"order and contact {owner} if stuck."
            for heading in sections
        )
        article_path = kb_dir / f"{slug}.md"
        article_path.write_text(
            f"---\n"
            f"owner: {owner}\n"
            f"tags: {tags}\n"
            f"updated: 2026-11-{rng.randint(1, 20):02d}\n"
            f"---\n"
            f"# {slug.replace('-', ' ').title()}\n\n"
            f"{body}\n",
            encoding="utf-8",
            newline="\n",
        )
        generated.append(article_path)

    now = datetime.now(UTC)
    rows = []
    for i in range(1, 1181):
        created = now - timedelta(
            days=rng.randint(2, 330),
            hours=rng.randint(0, 23),
        )
        closed = (
            created + timedelta(days=rng.randint(0, 9))
            if rng.random() < 0.6
            else None
        )
        rows.append(
            {
                "id": str(1000 + i),
                "title": rng.choice(TITLES),
                "priority": rng.choice(PRIORITY_VARIANTS),
                "category": rng.choice(CATEGORIES),
                "created_at": _format_date(created, rng),
                "closed_at": closed.strftime("%Y-%m-%d %H:%M:%S") if closed else "",
                "customer_id": f"C-{rng.randint(1, 60):03d}",
                "tags": "; ".join(rng.sample(TAGS, rng.randint(1, 3))),
            }
        )

    for row in rng.sample(rows, 12):
        row["title"] = ""
    for row in rng.sample(rows, 6):
        row["title"] = "ok"
    for row in rng.sample(rows, 5):
        row["id"] += "a"
    for row in rng.sample(rows, 8):
        row["created_at"] = rng.choice(["not a date", "31/02/2026", ""])
    for row in rng.sample(rows, 4):
        row["closed_at"] = "2020-01-01 00:00:00"
    for row in rng.sample(rows, 7):
        row["customer_id"] = "C-999"

    rows.extend(dict(row, priority="high") for row in rng.sample(rows, 24))
    rng.shuffle(rows)

    tickets_path = data_dir / "tickets.csv"
    with tickets_path.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    generated.append(tickets_path)

    customers_path = data_dir / "customers.csv"
    with customers_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["customer_id", "customer_name", "plan"])
        for customer_number in range(1, 61):
            writer.writerow(
                [
                    f"C-{customer_number:03d}",
                    f"Customer {customer_number}",
                    rng.choice(["basic", "pro", "enterprise"]),
                ]
            )
    generated.append(customers_path)

    articles_path = data_dir / "articles.json"
    articles_path.write_text(
        json.dumps(
            [
                {
                    "slug": slug,
                    "owner": owner,
                    "views": rng.randint(50, 5000),
                    "published": True,
                    "reviewed_by": None,
                }
                for slug, (owner, _, _) in ARTICLES.items()
            ],
            indent=2,
        ),
        encoding="utf-8",
        newline="\n",
    )
    generated.append(articles_path)

    events_path = data_dir / "events.jsonl"
    events = [json.dumps({"event": "login", "user": f"u{i}"}) for i in range(5)]
    events.insert(3, '{"event": "logout", "user": ')
    events_path.write_text("\n".join(events) + "\n", encoding="utf-8", newline="\n")
    generated.append(events_path)

    legacy_path = data_dir / "legacy_titles.txt"
    legacy_path.write_bytes("Caf\u00e9 wifi down\n".encode("latin-1") + b"Printer jam\n")
    generated.append(legacy_path)

    sources_path = data_dir / "sources.yaml"
    sources_path.write_text(
        "markdown:\n  path: kb\n"
        "csv:\n  path: tickets.csv\n  encoding: utf-8-sig\n"
        "api:\n  page_size: 20\n"
        "region: NO   # becomes False in PyYAML\n",
        encoding="utf-8",
        newline="\n",
    )
    generated.append(sources_path)

    export_path = data_dir / "tickets_export.csv"
    with export_path.open("w", encoding="utf-8", newline="\n") as export_file:
        for ticket_number in range(200_000):
            export_file.write(
                f"{ticket_number},Ticket {ticket_number},medium,network\n"
            )
    generated.append(export_path)

    return generated


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Generate the sample data files used in the Day 3 notebook."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "data",
        help="destination directory (default: ./data next to this script)",
    )
    parser.add_argument("--seed", type=int, default=7, help="random seed")
    args = parser.parse_args(argv)

    generated = generate_data(args.output_dir, args.seed)
    print(f"Generated {len(generated)} files under {args.output_dir.resolve()}:")
    for path in sorted(generated):
        print(f"  {path.relative_to(args.output_dir)}")


if __name__ == "__main__":
    main()
