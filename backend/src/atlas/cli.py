import argparse
from importlib.metadata import version

def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog = "atlas",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"atlas {version('atlas')}",
    )
    args = parser.parse_args(argv)