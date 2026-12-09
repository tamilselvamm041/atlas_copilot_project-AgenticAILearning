"""Export the FastAPI OpenAPI document for frontend client generation."""

import json
from pathlib import Path

from atlas.chat_api import app


def main() -> None:
    project_root = Path(__file__).resolve().parents[3]
    output_path = project_root / "frontend" / "openapi.json"
    output_path.write_text(
        json.dumps(app.openapi(), indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Exported OpenAPI schema to {output_path}")


if __name__ == "__main__":
    main()
