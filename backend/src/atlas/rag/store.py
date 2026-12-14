"""In-memory cosine Mini-RAG store."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .chunk import Chunk, chunk
from .embed import embed

BACKEND_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CORPUS = BACKEND_ROOT.parent / "data" / "corpus.jsonl"


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


def load(path: str | Path = DEFAULT_CORPUS) -> list[dict]:
    corpus_path = Path(path)
    if not corpus_path.is_absolute():
        corpus_path = BACKEND_ROOT.parent / corpus_path
    if not corpus_path.exists():
        raise FileNotFoundError(f"Corpus not found: {corpus_path}")
    return [
        json.loads(line)
        for line in corpus_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


class Store:
    def __init__(self) -> None:
        self.vecs = np.zeros((0, 384), dtype=np.float32)
        self.chunks: list[Chunk] = []

    def add(self, chunks: list[Chunk]) -> None:
        replacements = {item.id: item for item in chunks}
        doc_ids = {item.id.rsplit(":", 1)[0] for item in chunks}
        kept = [
            item
            for item in self.chunks
            if item.id not in replacements and item.id.rsplit(":", 1)[0] not in doc_ids
        ]
        combined = kept + list(replacements.values())
        if not combined:
            self.vecs = np.zeros((0, 384), dtype=np.float32)
            self.chunks = []
            return
        self.vecs = embed([item.text for item in combined])
        self.chunks = combined

    def search(self, question: str, k: int = 4, **where) -> list[Hit]:
        if not self.chunks:
            return []
        scores = self.vecs @ embed([question])[0]
        hits = [
            Hit(self.chunks[index], float(scores[index]))
            for index in np.argsort(-scores)
            if all(
                self.chunks[index].meta.get(key) == value
                for key, value in where.items()
            )
        ]
        return hits[:k]


store = Store()
store.add(
    [item for doc in load() if doc.get("status") == "published" for item in chunk(doc)]
)
