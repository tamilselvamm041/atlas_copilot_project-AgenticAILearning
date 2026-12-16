"""Ticket RAG with callback-based token and estimated-cost logging; no LangSmith traces."""

from __future__ import annotations

import argparse
import csv
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any
from uuid import UUID

import chromadb
from langchain_chroma import Chroma
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from langchain_core.outputs import LLMResult
from langchain_core.prompts import ChatPromptTemplate
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_openai import ChatOpenAI
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sentence_transformers import CrossEncoder

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_CSV = REPO_ROOT / "data" / "raw" / "tickets.csv"
VECTOR_STORE_DIR = BACKEND_DIR / ".cache" / "ticket_rag_costlogger_chroma"
COST_LOG = BACKEND_DIR / ".cache" / "ticket_rag_costs.jsonl"
COLLECTION_NAME = "support_tickets_costlogger"
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
CANDIDATE_COUNT = 10
RESULT_COUNT = 4

# Example USD prices per million tokens; update these if provider pricing changes.
MODEL_PRICES = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4o": (2.50, 10.00),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    atlas_llm_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="ATLAS_LLM_API_KEY",
    )
    openai_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="OPENAI_API_KEY",
    )
    llm_model: str = Field(default="gpt-4o-mini", validation_alias="ATLAS_LLM_MODEL")
    llm_base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias="ATLAS_LLM_BASE_URL",
    )


def api_key_from(settings: Settings) -> str:
    for secret in (settings.atlas_llm_api_key, settings.openai_api_key):
        if secret is not None:
            value = secret.get_secret_value().strip()
            if value:
                return value
    raise RuntimeError(
        "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env before running."
    )


def disable_langsmith_tracing() -> None:
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"


def load_tickets(csv_path: Path) -> list[Document]:
    if not csv_path.is_file():
        raise FileNotFoundError(f"Ticket CSV not found: {csv_path}")

    documents: list[Document] = []
    seen_ids: set[str] = set()
    with csv_path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames is None or not {"id", "text"}.issubset(reader.fieldnames):
            raise ValueError(f"{csv_path} must contain 'id' and 'text' columns.")

        for line_number, row in enumerate(reader, start=2):
            ticket_id = (row.get("id") or "").strip()
            text = (row.get("text") or "").strip()
            if not ticket_id or not text:
                raise ValueError(
                    f"Ticket CSV has a blank id or text value on line {line_number}."
                )
            if ticket_id in seen_ids:
                raise ValueError(f"Duplicate ticket id {ticket_id!r} in {csv_path}.")
            seen_ids.add(ticket_id)
            documents.append(
                Document(
                    page_content=f"Ticket {ticket_id}: {text}",
                    metadata={"ticket_id": ticket_id, "source": csv_path.name},
                )
            )

    if not documents:
        raise ValueError(f"No tickets found in {csv_path}.")
    return documents


def build_vector_store(documents: list[Document]) -> Chroma:
    embeddings = HuggingFaceEmbeddings(
        model_name=EMBEDDING_MODEL,
        encode_kwargs={"normalize_embeddings": True},
    )
    VECTOR_STORE_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(VECTOR_STORE_DIR))

    collections = client.list_collections()
    collection_names = {
        collection if isinstance(collection, str) else collection.name
        for collection in collections
    }
    if COLLECTION_NAME in collection_names:
        existing = client.get_collection(name=COLLECTION_NAME)
        existing_ids = existing.get(include=[])["ids"]
        if existing_ids:
            existing.delete(ids=existing_ids)

    store = Chroma(
        client=client,
        collection_name=COLLECTION_NAME,
        embedding_function=embeddings,
        collection_metadata={"hnsw:space": "cosine"},
    )
    store.add_documents(
        documents,
        ids=[f"ticket-{document.metadata['ticket_id']}" for document in documents],
    )
    return store


def retrieve_and_rerank(
    query: str,
    retriever: Any,
    reranker: CrossEncoder,
) -> list[tuple[Document, float]]:
    candidates = retriever.invoke(query)
    if not candidates:
        return []

    scores = reranker.predict(
        [[query, document.page_content] for document in candidates]
    )
    ranked = sorted(
        zip(candidates, scores, strict=True),
        key=lambda item: float(item[1]),
        reverse=True,
    )
    return [(document, float(score)) for document, score in ranked[:RESULT_COUNT]]


def estimated_cost_usd(
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
) -> float | None:
    if input_tokens is None or output_tokens is None:
        return None

    for model_prefix in sorted(MODEL_PRICES, key=len, reverse=True):
        if model.startswith(model_prefix):
            input_price, output_price = MODEL_PRICES[model_prefix]
            return (
                input_tokens * input_price + output_tokens * output_price
            ) / 1_000_000
    return None


class CostLoggerCallback(BaseCallbackHandler):
    def __init__(self, model_hint: str, log_path: Path = COST_LOG) -> None:
        super().__init__()
        self.raise_error = True
        self.model_hint = model_hint
        self.log_path = log_path
        self.started_at: dict[UUID, float] = {}
        self.records: list[dict[str, Any]] = []

    def on_llm_start(
        self,
        serialized: dict[str, Any],
        prompts: list[str],
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        self.started_at[run_id] = perf_counter()

    def on_llm_end(
        self,
        response: LLMResult,
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        llm_output = response.llm_output or {}
        model = str(
            llm_output.get("model_name") or llm_output.get("model") or self.model_hint
        )
        input_tokens: int | None = None
        output_tokens: int | None = None

        for generation_group in response.generations:
            for generation in generation_group:
                message = getattr(generation, "message", None)
                usage_metadata = getattr(message, "usage_metadata", None)
                response_metadata = getattr(message, "response_metadata", {}) or {}
                if usage_metadata:
                    input_tokens = usage_metadata.get("input_tokens")
                    output_tokens = usage_metadata.get("output_tokens")
                    model = str(response_metadata.get("model_name") or model)
                    break
            if input_tokens is not None and output_tokens is not None:
                break

        token_usage = llm_output.get("token_usage") or llm_output.get("usage") or {}
        if input_tokens is None:
            input_tokens = token_usage.get(
                "prompt_tokens", token_usage.get("input_tokens")
            )
        if output_tokens is None:
            output_tokens = token_usage.get(
                "completion_tokens", token_usage.get("output_tokens")
            )
        self._write_record(
            run_id=run_id,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            status="success",
        )

    def on_llm_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        self._write_record(
            run_id=run_id,
            model=self.model_hint,
            input_tokens=None,
            output_tokens=None,
            status=f"error:{type(error).__name__}",
        )

    def _write_record(
        self,
        *,
        run_id: UUID,
        model: str,
        input_tokens: int | None,
        output_tokens: int | None,
        status: str,
    ) -> None:
        amount = estimated_cost_usd(model, input_tokens, output_tokens)
        started = self.started_at.pop(run_id, None)
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "run_id": str(run_id),
            "model": model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "estimated_cost_usd": amount,
            "duration_ms": (
                round((perf_counter() - started) * 1000)
                if started is not None
                else None
            ),
            "status": status,
        }
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8", newline="\n") as output:
            output.write(json.dumps(record) + "\n")
        self.records.append(record)

    def print_summary(self) -> None:
        for record in self.records:
            print(
                "LLM callback: "
                f"model={record['model']} "
                f"input={record['input_tokens']} "
                f"output={record['output_tokens']} "
                f"duration_ms={record['duration_ms']} "
                f"status={record['status']}"
            )
            amount = record["estimated_cost_usd"]
            if amount is None:
                print("Estimated cost unavailable: usage or model pricing is unknown.")
            else:
                print(f"Estimated cost: ${amount:.8f} USD")


def format_context(results: list[tuple[Document, float]]) -> str:
    return "\n\n".join(
        f"[Ticket {document.metadata['ticket_id']} | reranker score: {score:.3f}]\n"
        f"{document.page_content}"
        for document, score in results
    )


def answer_query(query: str, csv_path: Path) -> None:
    settings = Settings()
    api_key = api_key_from(settings)
    tickets = load_tickets(csv_path)
    vector_store = build_vector_store(tickets)
    print(f"Ingested {len(tickets)} tickets into Chroma (cosine similarity).")

    retriever = vector_store.as_retriever(
        search_type="similarity",
        search_kwargs={"k": min(CANDIDATE_COUNT, len(tickets))},
    )
    print(f"Loading Hugging Face reranker: {RERANKER_MODEL}")
    reranker = CrossEncoder(RERANKER_MODEL)
    results = retrieve_and_rerank(query, retriever, reranker)
    if not results:
        print("No matching tickets were found.")
        return

    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                (
                    "You are a support-ticket assistant. Answer using only the "
                    "retrieved ticket records. Do not invent resolutions or facts. "
                    "If the records do not establish an answer, say so. Cite ticket "
                    "IDs when relevant.\n\nRetrieved tickets:\n{context}"
                ),
            ),
            ("human", "{question}"),
        ]
    )
    model = ChatOpenAI(
        model=settings.llm_model,
        api_key=api_key,
        base_url=settings.llm_base_url,
        temperature=0,
    )
    chain = prompt | model | StrOutputParser()
    cost_logger = CostLoggerCallback(settings.llm_model)
    try:
        answer = chain.invoke(
            {"question": query, "context": format_context(results)},
            config={"callbacks": [cost_logger]},
        )
    finally:
        cost_logger.print_summary()

    print("\nRelevant tickets:")
    for document, score in results:
        print(f"- {document.metadata['ticket_id']} (reranker score: {score:.3f})")
    print("\nAnswer:")
    print(answer)
    print(f"\nCost log appended to {COST_LOG}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ask about support tickets and log LLM usage with a callback."
    )
    parser.add_argument("query", help="Question to ask about the support tickets.")
    parser.add_argument(
        "--csv",
        type=Path,
        default=DEFAULT_CSV,
        help=f"CSV containing id,text columns (default: {DEFAULT_CSV}).",
    )
    return parser.parse_args()


def main() -> None:
    disable_langsmith_tracing()
    args = parse_args()
    answer_query(args.query, args.csv)


if __name__ == "__main__":
    main()
