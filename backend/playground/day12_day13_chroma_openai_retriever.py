# %%
"""Combined Day 12/13 ChromaDB retriever using OpenAI text-embedding-3-small."""

import json
import os
import re
from collections.abc import Callable
from pathlib import Path

import chromadb
from langsmith import Client, traceable
from langsmith.run_helpers import tracing_context
from langsmith.wrappers import wrap_openai
from openai import OpenAI
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

EMBEDDING_MODEL = "text-embedding-3-small"
CHUNK_SIZE = 180
CHUNK_OVERLAP = 30
BACKEND_ROOT = (
    Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
)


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
    langsmith_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="LANGSMITH_API_KEY",
    )
    langsmith_endpoint: str = Field(
        default="https://api.smith.langchain.com",
        validation_alias="LANGSMITH_ENDPOINT",
    )
    langsmith_agent_id: str = Field(
        default="atlas-copilot",
        validation_alias="LANGSMITH_AGENT_ID",
    )
    langsmith_agent_environment: str = Field(
        default="local",
        validation_alias="LANGSMITH_AGENT_ENVIRONMENT",
    )
    langsmith_tracing: bool = Field(
        default=True,
        validation_alias="LANGSMITH_TRACING",
    )


def configured_api_key(settings: Settings) -> str | None:
    for secret in (settings.atlas_llm_api_key, settings.openai_api_key):
        if secret is not None:
            value = secret.get_secret_value().strip()
            if value:
                return value
    return None


def configure_langsmith(settings: Settings) -> None:
    if not settings.langsmith_tracing:
        return
    if settings.langsmith_api_key is None:
        raise RuntimeError(
            "LangSmith tracing is enabled, but LANGSMITH_API_KEY is missing. "
            "Add your key to backend/.env."
        )
    api_key = settings.langsmith_api_key.get_secret_value().strip()
    if not api_key:
        raise RuntimeError(
            "LangSmith tracing is enabled, but LANGSMITH_API_KEY is empty. "
            "Add your key to backend/.env."
        )
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = api_key
    os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
    os.environ["LANGSMITH_AGENT_ID"] = settings.langsmith_agent_id
    os.environ["LANGSMITH_AGENT_ENVIRONMENT"] = settings.langsmith_agent_environment


def corpus_path() -> Path:
    for path in (
        Path.cwd() / "data" / "corpus.jsonl",
        Path.cwd().parent / "data" / "corpus.jsonl",
        Path.cwd().parent.parent / "data" / "corpus.jsonl",
    ):
        if path.is_file():
            return path
    raise FileNotFoundError(
        "Could not find data/corpus.jsonl; run from the repository root or backend."
    )


def load_chunks(path: Path) -> tuple[list[str], list[str], list[dict]]:
    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        doc = json.loads(line)
        if doc.get("status") != "published":
            continue
        chunk_index = 0
        for block in re.split(r"^## ", doc["text"], flags=re.MULTILINE)[1:]:
            heading, _, body = block.partition("\n")
            words = body.split()
            step = CHUNK_SIZE - CHUNK_OVERLAP
            for start in range(0, max(len(words) - CHUNK_OVERLAP, 1), step):
                ids.append(f"{doc['id']}:{chunk_index}")
                chunk_index += 1
                documents.append(
                    f"{doc['title']} > {heading.strip()}\n"
                    + " ".join(words[start : start + CHUNK_SIZE])
                )
                metadatas.append(
                    {
                        "doc_id": doc["id"],
                        "title": doc["title"],
                        "team": doc["team"],
                        "status": doc["status"],
                        "url": doc["url"],
                    }
                )
    return ids, documents, metadatas


def openai_embeddings(texts: list[str]) -> list[list[float]]:
    settings = Settings()
    api_key = configured_api_key(settings)
    if api_key is None:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env before running."
        )
    client = wrap_openai(OpenAI(api_key=api_key, base_url=settings.llm_base_url))
    result = client.embeddings.create(model=EMBEDDING_MODEL, input=texts)
    return [item.embedding for item in result.data]


def build_retriever(
    ids: list[str],
    documents: list[str],
    metadatas: list[dict],
    embed: Callable[[list[str]], list[list[float]]] = openai_embeddings,
):
    # A fresh in-memory client and collection ensure this demo never changes an existing index.
    client = chromadb.EphemeralClient()
    collection = client.create_collection(
        name="atlas_openai_small_demo",
        metadata={"hnsw:space": "cosine"},
    )
    collection.add(
        ids=ids,
        documents=documents,
        metadatas=metadatas,
        embeddings=embed(documents),
    )

    @traceable(name="Chroma similarity search", run_type="retriever")
    def retrieve(question: str, k: int = 4, where: dict | None = None) -> list[dict]:
        result = collection.query(
            query_embeddings=embed([question]),
            n_results=k,
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        return [
            {
                "id": item_id,
                "text": text,
                "metadata": metadata,
                "similarity": 1 - distance,
            }
            for item_id, text, metadata, distance in zip(
                result["ids"][0],
                result["documents"][0],
                result["metadatas"][0],
                result["distances"][0],
            )
        ]

    return retrieve


@traceable(name="Atlas Chroma OpenAI retriever", run_type="chain")
def run_demo(question: str) -> list[dict]:
    chunk_ids, chunk_texts, chunk_metadata = load_chunks(corpus_path())
    retrieve = build_retriever(chunk_ids, chunk_texts, chunk_metadata)
    return retrieve(question, k=3)


if __name__ == "__main__":
    configure_langsmith(Settings())
    langsmith_client = Client()
    try:
        with tracing_context(client=langsmith_client):
            hits = run_demo("VPN disconnects on home Wi-Fi; how do I fix it?")
            for hit in hits:
                print(
                    f"{hit['id']}  similarity={hit['similarity']:.3f}  "
                    f"{hit['metadata']['title']}"
                )
                print(f"  {hit['text'][:240]}")
    finally:
        langsmith_client.flush(timeout=10)
