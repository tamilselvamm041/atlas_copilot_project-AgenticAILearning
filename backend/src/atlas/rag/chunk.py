"""Structure-aware chunking for Atlas corpus documents."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    id: str
    text: str
    meta: dict


def chunk(doc: dict, size: int = 180, overlap: int = 30) -> list[Chunk]:
    meta = {
        key: doc[key]
        for key in ("id", "title", "team", "status", "updated", "url")
        if key in doc
    }
    meta["doc_id"] = doc["id"]
    chunks: list[Chunk] = []
    for block in re.split(r"^## ", doc["text"], flags=re.MULTILINE)[1:]:
        heading, _, body = block.partition("\n")
        words = body.split()
        step = size - overlap
        for start in range(0, max(len(words) - overlap, 1), step):
            text = f"{doc['title']} > {heading.strip()}\n" + " ".join(
                words[start : start + size]
            )
            chunks.append(Chunk(f"{doc['id']}:{len(chunks)}", text, meta.copy()))
    return chunks
