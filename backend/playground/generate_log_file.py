import argparse
import random
from datetime import datetime, timedelta
from itertools import islice
from pathlib import Path


def make_support_log(path: Path, n: int = 50_000, seed: int = 7) -> Path:
    if n < 0:
        raise ValueError("n must be non-negative")

    rng = random.Random(seed)
    codes = [
        "E1042", "E2001", "E3003", "E4004", "E5005", "E6006",
        "E7007", "E8008", "E9009", "E1100", "E1200", "E1300",
    ]
    weights = [30, 12, 9, 7, 6, 5, 4, 3, 2, 2, 1, 1]
    messages = {
        "E1042": "Disk quota exceeded",
        "E2001": "Upstream timeout",
        "E3003": "Auth token expired",
        "E4004": "Ticket not found",
        "E5005": "Rate limit hit",
        "E6006": "Index rebuild failed",
        "E7007": "Mailbox unreachable",
        "E8008": "Bad request payload",
        "E9009": "Certificate expired",
        "E1100": "VPN tunnel dropped",
        "E1200": "SSO redirect loop",
        "E1300": "Queue backlog high",
    }
    infos = ["started", "user login ok", "cache warmed", "sync complete", "heartbeat"]
    warns = ["slow query 2.3s", "retrying request", "memory at 81%", "deprecated endpoint used"]
    start = datetime(2026, 11, 20, 0, 0, 0)
    previous_line: str | None = None

    with path.open("w", encoding="utf-8") as log_file:
        for i in range(n):
            ts = (start + timedelta(seconds=i)).strftime("%Y-%m-%d %H:%M:%S")
            r = rng.random()
            if previous_line is not None and r < 0.05:
                line = previous_line
            elif r < 0.07:
                line = rng.choice(["garbage line", "", "#### truncated", f"{ts} ERROR"])
            elif r < 0.47:
                code = rng.choices(codes, weights)[0]
                line = f"{ts} ERROR {code} {messages[code]}"
            elif r < 0.67:
                line = f"{ts} WARN {rng.choice(warns)}"
            else:
                line = f"{ts} INFO {rng.choice(infos)}"

            log_file.write(line + "\n")
            previous_line = line

    return path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate a sample support log file.")
    default_log = Path(__file__).resolve().parents[2] / "data" / "support.log"
    parser.add_argument("path", nargs="?", type=Path, default=default_log)
    parser.add_argument("--count", type=int, default=50_000, help="number of log lines")
    parser.add_argument("--seed", type=int, default=7, help="random seed")
    args = parser.parse_args(argv)

    log = make_support_log(args.path, args.count, args.seed)
    with log.open(encoding="utf-8") as log_file:
        line_count = sum(1 for _ in log_file)
    print(f"{log.name}: {line_count:,} lines")
    with log.open(encoding="utf-8") as log_file:
        print(*islice(log_file, 6), sep="", end="")


if __name__ == "__main__":
    main()