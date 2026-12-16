"""Ticket RAG with Chroma cosine retrieval and a Hugging Face cross-encoder reranker."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Any

import chromadb
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_openai import ChatOpenAI
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sentence_transformers import CrossEncoder

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_CSV = REPO_ROOT / "data" / "raw" / "tickets.csv"
VECTOR_STORE_DIR = BACKEND_DIR / ".cache" / "ticket_rag_v2_chroma"
COLLECTION_NAME = "support_tickets_v2"
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
CANDIDATE_COUNT = 10
RESULT_COUNT = 4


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

    pairs = [[query, document.page_content] for document in candidates]
    scores = reranker.predict(pairs)
    ranked = sorted(
        zip(candidates, scores, strict=True),
        key=lambda item: float(item[1]),
        reverse=True,
    )
    return [(document, float(score)) for document, score in ranked[:RESULT_COUNT]]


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
                    "You are a support-ticket assistant. Answer the user's question "
                    "using only the retrieved ticket records below. Do not invent "
                    "resolutions or facts. If the records do not establish an answer, "
                    "say what related tickets show and that no confirmed answer is "
                    "present in them. Cite ticket IDs when relevant.\n\n"
                    "Retrieved tickets:\n{context}"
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
    answer = chain.invoke({"question": query, "context": format_context(results)})

    print("\nRelevant tickets:")
    for document, score in results:
        print(f"- {document.metadata['ticket_id']} (reranker score: {score:.3f})")
    print("\nAnswer:")
    print(answer)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ask a question over the ticket CSV with reranked LangChain RAG."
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
    args = parse_args()
    answer_query(args.query, args.csv)


if __name__ == "__main__":
    main()
