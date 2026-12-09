"""Play with a paginated, rate-limited mock ticket API and a JSONL sink."""

import argparse
import json
import random
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx


FAIL_RATE = 0.15
DEFAULT_PAGE_SIZE = 20
DEFAULT_TRIES = 5
DEFAULT_OUTPUT = Path(__file__).resolve().parents[3] / "data" / "ingest" / "api_tickets.jsonl"


def build_records() -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    records = [
        {
            "id": ticket_id,
            "title": f"Ticket {ticket_id}",
            "priority": "HIGH ",
            "category": "network",
            "created_at": (now - timedelta(days=96 - ticket_id)).isoformat(),
        }
        for ticket_id in range(1, 96)
    ]
    records[17]["id"] = "not-a-number"
    return records


def build_handler(
    records: list[dict[str, Any]],
    fail_rate: float,
    seed: int,
):
    rng = random.Random(seed)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method != "GET" or request.url.path != "/tickets":
            return httpx.Response(404)
        if rng.random() < fail_rate:
            return httpx.Response(429, headers={"Retry-After": "1"})

        try:
            page = int(request.url.params.get("page", "1"))
            size = int(request.url.params.get("size", str(DEFAULT_PAGE_SIZE)))
        except ValueError:
            return httpx.Response(400, json={"error": "page and size must be integers"})
        if page < 1 or size < 1:
            return httpx.Response(400, json={"error": "page and size must be positive"})

        start = (page - 1) * size
        items = records[start:start + size]
        next_page = page + 1 if start + size < len(records) else None
        return httpx.Response(200, json={"items": items, "next_page": next_page})

    return handler


def make_client(
    records: list[dict[str, Any]],
    *,
    fail_rate: float = FAIL_RATE,
    seed: int = 3,
) -> httpx.Client:
    handler = build_handler(records, fail_rate, seed)
    return httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://mock.atlas",
        headers={"Accept": "application/json"},
        timeout=10.0,
    )


def get_with_retry(
    client: httpx.Client,
    path: str,
    *,
    params: dict[str, int],
    tries: int,
) -> httpx.Response:
    for attempt in range(1, tries + 1):
        response = client.get(path, params=params)
        if response.status_code != 429:
            response.raise_for_status()
            return response
        if attempt == tries:
            response.raise_for_status()

        retry_after = response.headers.get("Retry-After")
        delay = min(float(retry_after), 10.0) if retry_after and retry_after.isdigit() else min(
            2 ** (attempt - 1), 10
        )
        print(f"Rate limited; retrying in {delay:g}s (attempt {attempt + 1}/{tries})")
        time.sleep(delay)

    raise RuntimeError("Retry loop ended without a response")


def fetch_all(
    client: httpx.Client,
    *,
    page_size: int = DEFAULT_PAGE_SIZE,
    tries: int = DEFAULT_TRIES,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    page: int | None = 1
    while page is not None:
        response = get_with_retry(
            client,
            "/tickets",
            params={"page": page, "size": page_size},
            tries=tries,
        )
        body = response.json()
        if not isinstance(body, dict):
            raise ValueError("The API response must be a JSON object")
        items = body.get("items")
        next_page = body.get("next_page")
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ValueError("The API response 'items' must be a list of objects")
        if next_page is not None and not isinstance(next_page, int):
            raise ValueError("The API response 'next_page' must be an integer or null")
        records.extend(items)
        page = next_page
    return records


def clear_output(path: Path) -> None:
    if path.exists():
        if not path.is_file():
            raise IsADirectoryError(f"Refusing to clear a non-file path: {path}")
        path.unlink()
        print(f"Cleared ingest output: {path}")
    else:
        print(f"No ingest output to clear: {path}")


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as output:
        for record in records:
            output.write(json.dumps(record, ensure_ascii=False) + "\n")


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Fetch mock ticket pages and optionally write them as JSONL."
    )
    parser.add_argument("action", choices=("clear", "fetch", "ingest"))
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="JSONL ingest destination (default: data/ingest/api_tickets.jsonl)",
    )
    parser.add_argument("--page-size", type=positive_int, default=DEFAULT_PAGE_SIZE)
    parser.add_argument("--tries", type=positive_int, default=DEFAULT_TRIES)
    parser.add_argument("--fail-rate", type=float, default=FAIL_RATE)
    args = parser.parse_args(argv)
    if not 0 <= args.fail_rate <= 1:
        parser.error("--fail-rate must be between 0 and 1")

    if args.action == "clear":
        clear_output(args.output)
        return

    records = build_records()
    with make_client(records, fail_rate=args.fail_rate) as client:
        fetched = fetch_all(client, page_size=args.page_size, tries=args.tries)

    if args.action == "fetch":
        print(f"Fetched {len(fetched)} records")
        for record in fetched[:3]:
            print(json.dumps(record, ensure_ascii=False))
        return

    write_jsonl(args.output, fetched)
    print(f"Ingested {len(fetched)} records into {args.output.resolve()}")


if __name__ == "__main__":
    main()
