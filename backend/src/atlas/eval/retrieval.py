"""BM25, dense retrieval, and reciprocal-rank fusion for the eval harness."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from rank_bm25 import BM25Okapi

from atlas.rag import Chunk, Hit, Store


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower())


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[str]],
    k: int = 60,
) -> list[str]:
    if k <= 0:
        raise ValueError("RRF k must be greater than zero")
    scores: dict[str, float] = {}
    for ranking in rankings:
        seen: set[str] = set()
        for rank, item_id in enumerate(ranking, start=1):
            if item_id in seen:
                continue
            seen.add(item_id)
            scores[item_id] = scores.get(item_id, 0.0) + 1 / (k + rank)
    return sorted(scores, key=lambda item_id: scores[item_id], reverse=True)


class HybridIndex:
    def __init__(self, chunks: Sequence[Chunk], store: Store) -> None:
        if not chunks:
            raise ValueError("Cannot build a hybrid index without chunks")
        self.chunks = {item.id: item for item in chunks}
        self.store = store
        self.sparse = BM25Okapi([words(item.text) for item in chunks])
        self.chunk_ids = list(self.chunks)

    def dense(self, query: str, k: int = 20) -> list[Hit]:
        return self.store.search(query, k=min(k, len(self.chunks)))

    def sparse_search(self, query: str, k: int = 20) -> list[Chunk]:
        scores = self.sparse.get_scores(words(query))
        order = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
        return [
            self.chunks[self.chunk_ids[index]] for index in order if scores[index] > 0
        ][:k]

    def hybrid(
        self,
        query: str,
        k: int = 20,
        dense_query: str | None = None,
    ) -> list[Hit]:
        dense_hits = self.dense(dense_query or query, k)
        sparse_hits = self.sparse_search(query, k)
        ranked_ids = reciprocal_rank_fusion(
            [
                [hit.chunk.id for hit in sparse_hits],
                [hit.chunk.id for hit in dense_hits],
            ]
        )
        dense_scores = {hit.chunk.id: hit.score for hit in dense_hits}
        return [
            Hit(self.chunks[item_id], dense_scores.get(item_id, 0.0))
            for item_id in ranked_ids[:k]
        ]


def rerank(
    query: str,
    candidates: Sequence[Hit],
    score_pairs: Callable[[list[tuple[str, str]]], Sequence[float]],
    top_n: int = 4,
) -> list[Hit]:
    if top_n <= 0:
        raise ValueError("top_n must be greater than zero")
    pairs = [(query, hit.chunk.text) for hit in candidates]
    scores = score_pairs(pairs)
    if len(scores) != len(candidates):
        raise ValueError("Reranker must return one score per candidate")
    ordered = sorted(
        zip(candidates, scores),
        key=lambda item: float(item[1]),
        reverse=True,
    )
    return [Hit(hit.chunk, float(score)) for hit, score in ordered[:top_n]]
