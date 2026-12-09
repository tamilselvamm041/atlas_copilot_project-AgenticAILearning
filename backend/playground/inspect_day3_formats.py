"""Demonstrate YAML config loading, Markdown sections, and CSV BOM handling."""

import argparse
import csv
import re
from pathlib import Path

import yaml


SECTION_HEADING = re.compile(r"(?m)^##[ \t]+(.+?)[ \t]*$")


def load_config(path: Path) -> dict[object, object]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError(f"Expected a YAML mapping in {path}")
    return config


def configured_path(config: dict[object, object], key: str, config_path: Path) -> Path:
    section = config.get(key)
    if not isinstance(section, dict):
        raise ValueError(f"Expected '{key}' to be a mapping in {config_path}")
    value = section.get("path")
    if not isinstance(value, str):
        raise ValueError(f"Expected '{key}.path' to be a string in {config_path}")
    return config_path.parent / value


def split_markdown_sections(text: str) -> list[tuple[str, str]]:
    matches = list(SECTION_HEADING.finditer(text))
    sections = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections.append((match.group(1).strip(), text[match.end():end].strip()))
    return sections


def first_csv_column(path: Path, encoding: str) -> str:
    with path.open(encoding=encoding, newline="") as csv_file:
        fieldnames = csv.DictReader(csv_file).fieldnames
    if not fieldnames:
        raise ValueError(f"No header row found in {path}")
    return fieldnames[0]


def run(data_dir: Path) -> None:
    config_path = data_dir / "sources.yaml"
    config = load_config(config_path)
    article_dir = configured_path(config, "markdown", config_path)
    csv_path = configured_path(config, "csv", config_path)

    article_path = article_dir / "expense-claims.md"
    sections = split_markdown_sections(article_path.read_text(encoding="utf-8"))
    for heading, _ in sections:
        print(f"heading: {heading}")

    for encoding in ("utf-8", "utf-8-sig"):
        print(encoding, repr(first_csv_column(csv_path, encoding)))

    region = config.get("region")
    print(f"region from YAML: {region!r} ({type(region).__name__})")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Inspect the Day 3 YAML, Markdown, and CSV examples."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "data",
        help="directory containing sources.yaml and the sample data",
    )
    args = parser.parse_args(argv)
    run(args.data_dir)


if __name__ == "__main__":
    main()
