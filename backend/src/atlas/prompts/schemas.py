"""Triage response schemas and OpenAI strict-schema conversion."""

from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["low", "medium", "high", "urgent"]
Team = Literal["network", "identity", "hardware", "software"]
_UNSUPPORTED_SCHEMA_KEYS = {
    "default",
    "maxLength",
    "minLength",
    "maximum",
    "minimum",
    "title",
}


class TriageDirect(BaseModel):
    severity: Severity
    team: Team | None


class TriageReasoned(BaseModel):
    reasoning: str = Field(
        max_length=300,
        description="Which severity rule applies, in two sentences",
    )
    severity: Severity
    team: Team | None


def strict_schema(model: type[BaseModel]) -> dict[str, object]:
    """Convert a Pydantic schema to the provider's strict JSON Schema subset."""
    schema = model.model_json_schema()

    def clean(node: object) -> None:
        if isinstance(node, dict):
            for key in list(node):
                if key in _UNSUPPORTED_SCHEMA_KEYS:
                    del node[key]
            properties = node.get("properties")
            if node.get("type") == "object" and isinstance(properties, dict):
                node["required"] = list(properties)
                node["additionalProperties"] = False
            for child in node.values():
                clean(child)
        elif isinstance(node, list):
            for child in node:
                clean(child)

    clean(schema)
    return schema


def response_format(model: type[BaseModel]) -> dict[str, object]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": model.__name__.lower(),
            "strict": True,
            "schema": strict_schema(model),
        },
    }
