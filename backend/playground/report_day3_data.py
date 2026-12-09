"""List generated Day 3 data files and count ticket CSV lines."""

import argparse
from pathlib import Path


def report(data_dir: Path) -> None:
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Data directory does not exist: {data_dir}")

    files = sorted(
        (path for path in data_dir.rglob("*") if path.is_file()),
        key=lambda path: path.relative_to(data_dir).as_posix(),
    )
    for path in files:
        relative_path = path.relative_to(data_dir).as_posix()
        print(
            f"{relative_path:<28} {path.suffix:<7} "
            f"{path.stat().st_size:>10,} bytes"
        )

    tickets_path = data_dir / "tickets.csv"
    if not tickets_path.is_file():
        raise FileNotFoundError(f"Ticket CSV does not exist: {tickets_path}")

    with tickets_path.open(encoding="utf-8-sig", newline="") as tickets_file:
        line_count = sum(1 for _ in tickets_file)
    print(f"{line_count} lines in tickets.csv")
    print(f"{line_count} {tickets_path.resolve()}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Show file sizes and the line count for generated Day 3 data."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "data",
        help="directory to report (default: ./data next to this script)",
    )
    args = parser.parse_args(argv)
    report(args.data_dir)


if __name__ == "__main__":
    main()
