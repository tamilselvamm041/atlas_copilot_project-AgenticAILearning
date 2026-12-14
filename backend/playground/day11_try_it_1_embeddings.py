"""Compare IT ticket title embeddings with OpenAI's text-embedding-3-small."""

from __future__ import annotations

from collections.abc import Sequence
from math import isfinite, sqrt
from pathlib import Path

from openai import OpenAI
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]
EMBEDDING_MODEL = "text-embedding-3-small"
TICKET_TITLES = [
    "VPN keeps disconnecting at home",
    "Remote access tunnel keeps failing",
    "Forgot my password",
    "Password reset link expired",
    "Printer prints faded pages",
    "Printer is jammed again",
    "Laptop won't turn on",
    "Need access to the Finance drive",
    "Outlook out-of-office setup",
    "Wi-Fi password for guests",
]
NEGATION_PAIR = ["VPN works", "VPN does not work"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_prefix="ATLAS_",
    )

    atlas_llm_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="ATLAS_LLM_API_KEY",
    )
    openai_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="OPENAI_API_KEY",
    )
    llm_base_url: str = "https://api.openai.com/v1"


def configured_api_key(settings: Settings) -> str | None:
    for secret in (settings.atlas_llm_api_key, settings.openai_api_key):
        if secret is not None:
            value = secret.get_secret_value().strip()
            if value:
                return value
    return None


def dot_product(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right):
        raise ValueError("Vectors must have the same number of dimensions")
    return sum(a * b for a, b in zip(left, right))


def normalize_vector(vector: Sequence[float]) -> list[float]:
    norm = sqrt(dot_product(vector, vector))
    if norm == 0:
        raise ValueError("Cannot normalize a zero-length vector")
    return [value / norm for value in vector]


def similarity_matrix(
    vectors: Sequence[Sequence[float]], *, normalize: bool
) -> list[list[float]]:
    if not vectors:
        raise ValueError("At least one vector is required")
    dimensions = len(vectors[0])
    if dimensions == 0 or any(len(vector) != dimensions for vector in vectors):
        raise ValueError("Vectors must have the same non-zero number of dimensions")
    if any(not isfinite(value) for vector in vectors for value in vector):
        raise ValueError("Vector values must be finite")

    prepared = (
        [normalize_vector(vector) for vector in vectors]
        if normalize
        else [list(vector) for vector in vectors]
    )
    return [[dot_product(left, right) for right in prepared] for left in prepared]


def nearest_neighbors(
    labels: Sequence[str], matrix: Sequence[Sequence[float]]
) -> list[tuple[int, float]]:
    count = len(labels)
    if count < 2 or len(matrix) != count:
        raise ValueError(
            "At least two labels and a matching similarity matrix are required"
        )
    if any(len(row) != count for row in matrix):
        raise ValueError("The similarity matrix must be square")

    neighbors: list[tuple[int, float]] = []
    for row_index, row in enumerate(matrix):
        best_index = max(
            (index for index in range(count) if index != row_index),
            key=row.__getitem__,
        )
        neighbors.append((best_index, row[best_index]))
    return neighbors


def embed_texts(client: OpenAI, texts: Sequence[str]) -> list[list[float]]:
    response = client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=list(texts),
        encoding_format="float",
    )
    ordered = sorted(response.data, key=lambda item: item.index)
    if len(ordered) != len(texts) or [item.index for item in ordered] != list(
        range(len(texts))
    ):
        raise RuntimeError("The embeddings response did not contain every input")
    return [item.embedding for item in ordered]


def print_similarity_matrix(
    labels: Sequence[str], matrix: Sequence[Sequence[float]]
) -> None:
    print("Cosine similarity matrix (explicitly normalized vectors):")
    print("     " + " ".join(f"{index:>7}" for index in range(1, len(labels) + 1)))
    for index, row in enumerate(matrix, start=1):
        print(f"{index:>3}  " + " ".join(f"{score:>7.3f}" for score in row))
    print("Title index:")
    for index, title in enumerate(labels, start=1):
        print(f"  {index:>2}. {title}")


def print_neighbors(
    labels: Sequence[str],
    neighbors: Sequence[tuple[int, float]],
    heading: str,
) -> None:
    print(heading)
    for title, (neighbor_index, score) in zip(labels, neighbors):
        print(f"  {title} -> {labels[neighbor_index]} ({score:.3f})")


def main() -> None:
    settings = Settings()
    api_key = configured_api_key(settings)
    if api_key is None:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env before running"
        )

    with OpenAI(
        api_key=api_key,
        base_url=settings.llm_base_url,
        timeout=30.0,
        max_retries=2,
    ) as client:
        vectors = embed_texts(client, [*TICKET_TITLES, *NEGATION_PAIR])

    title_vectors = vectors[: len(TICKET_TITLES)]
    normalized_matrix = similarity_matrix(title_vectors, normalize=True)
    raw_matrix = similarity_matrix(title_vectors, normalize=False)
    normalized_neighbors = nearest_neighbors(TICKET_TITLES, normalized_matrix)
    raw_neighbors = nearest_neighbors(TICKET_TITLES, raw_matrix)

    print(f"Embedding model: {EMBEDDING_MODEL}")
    print_similarity_matrix(TICKET_TITLES, normalized_matrix)
    print_neighbors(
        TICKET_TITLES,
        normalized_neighbors,
        "\nNearest neighbors (explicitly normalized):",
    )
    print_neighbors(
        TICKET_TITLES,
        raw_neighbors,
        "\nNearest neighbors (raw dot product, without explicit normalization):",
    )
    changed = sum(
        normalized[0] != raw[0]
        for normalized, raw in zip(normalized_neighbors, raw_neighbors)
    )
    print(f"\nTitles whose nearest neighbor changes: {changed}/{len(TICKET_TITLES)}")

    negation_left, negation_right = vectors[-2:]
    raw_score = dot_product(negation_left, negation_right)
    cosine_score = dot_product(
        normalize_vector(negation_left), normalize_vector(negation_right)
    )
    print("\nNegation comparison:")
    print(f"  {NEGATION_PAIR[0]!r} vs {NEGATION_PAIR[1]!r}")
    print(f"  raw dot product: {raw_score:.3f}")
    print(f"  cosine similarity: {cosine_score:.3f}")
    print(
        "  Discuss whether the similarity score reflects the change in meaning; "
        "embedding similarity is not a truth check."
    )

    norms = [sqrt(dot_product(vector, vector)) for vector in title_vectors]
    print(
        "\nProvider vector norms (text-embedding-3-small responses are normalized): "
        f"min={min(norms):.4f}, max={max(norms):.4f}"
    )


if __name__ == "__main__":
    main()
