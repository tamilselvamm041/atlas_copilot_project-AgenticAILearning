"""Normalized embedding support for Mini-RAG."""

from __future__ import annotations

import numpy as np
from sentence_transformers import SentenceTransformer

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
_MODEL: SentenceTransformer | None = None


def get_model() -> SentenceTransformer:
    global _MODEL
    if _MODEL is None:
        _MODEL = SentenceTransformer(MODEL_NAME)
    return _MODEL


def embed(texts: list[str]) -> np.ndarray:
    vectors = get_model().encode(texts, normalize_embeddings=True)
    return np.asarray(vectors, dtype=np.float32)
