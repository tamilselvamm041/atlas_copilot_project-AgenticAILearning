"""Idempotent corpus ingestion for the in-memory Mini-RAG store."""

from __future__ import annotations

import sys
from pathlib import Path

from .chunk import chunk
from .store import Store, load


def ingest(
    path: str | Path = "data/corpus.jsonl",
    target: Store | None = None,
) -> dict:
    docs = load(path)
    chunks = [
        item for doc in docs if doc.get("status") == "published" for item in chunk(doc)
    ]
    target = target or Store()
    target.add(chunks)
    return {
        "documents": len(docs),
        "chunks": len(chunks),
        "in_store": len(target.chunks),
    }


if __name__ == "__main__":
    corpus = sys.argv[1] if len(sys.argv) > 1 else "data/corpus.jsonl"
    print(ingest(corpus))
