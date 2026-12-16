"""Deterministic retrieval and latency metrics for RAG evaluation."""

from __future__ import annotations

from collections.abc import Sequence
from statistics import median
from typing import Protocol


class HasDocumentId(Protocol):
    @property
    def meta(self) -> dict: ...


class HasChunk(Protocol):
    chunk: HasDocumentId


def _doc_id(hit: HasDocumentId | HasChunk | dict) -> str:
    if isinstance(hit, dict):
        return str(hit.get("doc_id") or hit.get("metadata", {}).get("doc_id", ""))
    if hasattr(hit, "chunk"):
        return str(hit.chunk.meta["doc_id"])
    return str(hit.meta["doc_id"])


def context_recall(
    hits: Sequence[HasDocumentId | HasChunk | dict],
    relevant_ids: set[str],
) -> float | None:
    if not relevant_ids:
        return None
    found = {_doc_id(hit) for hit in hits}
    return len(found & relevant_ids) / len(relevant_ids)


def context_precision(
    hits: Sequence[HasDocumentId | HasChunk | dict],
    relevant_ids: set[str],
) -> float:
    if not hits:
        return 1.0 if not relevant_ids else 0.0
    found = 0
    total = 0.0
    for rank, hit in enumerate(hits, start=1):
        if _doc_id(hit) in relevant_ids:
            found += 1
            total += found / rank
    return total / max(found, 1)


def percentile_50(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("p50 requires at least one measurement")
    return float(median(values))
