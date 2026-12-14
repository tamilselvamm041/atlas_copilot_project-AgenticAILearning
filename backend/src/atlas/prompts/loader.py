"""Load strict, versioned Jinja prompt templates."""

import hashlib
import logging
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
TEMPLATES = {
    "ask": {
        "v1": "ask/v1.j2",
    },
    "triage": {
        "v1": "triage/v1.j2",
        "v2": "triage/v2.j2",
        "v3": "triage/v3.j2",
        "v4": "triage/v4.j2",
        "v5": "triage/v5.j2",
    },
}
logger = logging.getLogger(__name__)
_environment = Environment(
    loader=FileSystemLoader(TEMPLATE_DIR),
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=True,
)


def render_prompt(family: str, version: str, **variables: object) -> tuple[str, str]:
    """Render a prompt and return its text and source-hash prompt id."""
    try:
        template_name = TEMPLATES[family][version]
    except KeyError as error:
        raise ValueError(f"Unknown prompt version {family}@{version}") from error

    template_path = TEMPLATE_DIR / template_name
    source_hash = hashlib.sha256(template_path.read_bytes()).hexdigest()[:8]
    rendered = _environment.get_template(template_name).render(**variables)
    prompt_id = f"{family}@{version}#{source_hash}"
    logger.info("Using prompt_id=%s", prompt_id)
    return rendered, prompt_id
