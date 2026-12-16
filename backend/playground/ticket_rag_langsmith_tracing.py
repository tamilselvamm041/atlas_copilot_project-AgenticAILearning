"""Ticket RAG with callback cost logging and LangSmith agent tracing."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any, Literal
from uuid import UUID

import chromadb
from langchain_chroma import Chroma
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from langchain_core.outputs import LLMResult
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableBranch, RunnableLambda
from langchain_core.tracers.langchain import LangChainTracer
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_openai import ChatOpenAI
from langsmith import Client, agent_address
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sentence_transformers import CrossEncoder

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_CSV = REPO_ROOT / "data" / "raw" / "tickets.csv"
VECTOR_STORE_DIR = BACKEND_DIR / ".cache" / "ticket_rag_langsmith_chroma"
COST_LOG = BACKEND_DIR / ".cache" / "ticket_rag_langsmith_costs.jsonl"
COLLECTION_NAME = "support_tickets_langsmith"
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
DEFAULT_LANGSMITH_ENDPOINT = "https://api.smith.langchain.com"
DEFAULT_LANGSMITH_AGENT_ID = "atlas-copilot"
DEFAULT_LANGSMITH_AGENT_ENVIRONMENT = "local"
EXPENSIVE_CLASSIFIER_MODEL = "gpt-5.1"
CHEAP_CLASSIFIER_MODEL = "gpt-4o-mini"
CANDIDATE_COUNT = 10
RESULT_COUNT = 4

# Standard USD prices per million input, output, and cached-input tokens.
MODEL_PRICES = {
    "gpt-5.1": (1.25, 10.00, 0.125),
    "gpt-4o-mini": (0.15, 0.60, 0.075),
    "gpt-4.1-mini": (0.40, 1.60, 0.10),
    "gpt-4.1": (2.00, 8.00, 0.50),
    "gpt-4o": (2.50, 10.00, 1.25),
}


class TicketIntent(BaseModel):
    route: Literal["account_access", "ticket_retrieval"]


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
    langsmith_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="LANGSMITH_API_KEY",
    )
    langsmith_endpoint: str = Field(
        default=DEFAULT_LANGSMITH_ENDPOINT,
        validation_alias="LANGSMITH_ENDPOINT",
    )
    langsmith_agent_id: str = Field(
        default=DEFAULT_LANGSMITH_AGENT_ID,
        validation_alias="LANGSMITH_AGENT_ID",
    )
    langsmith_agent_environment: str = Field(
        default=DEFAULT_LANGSMITH_AGENT_ENVIRONMENT,
        validation_alias="LANGSMITH_AGENT_ENVIRONMENT",
    )
    langsmith_workspace_id: str | None = Field(
        default=None,
        validation_alias="LANGSMITH_WORKSPACE_ID",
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


def configure_langsmith(settings: Settings) -> tuple[Client, Any]:
    if settings.langsmith_api_key is None:
        raise RuntimeError(
            "LangSmith tracing is enabled, but LANGSMITH_API_KEY is missing. "
            "Add it to backend/.env."
        )
    langsmith_key = settings.langsmith_api_key.get_secret_value().strip()
    if not langsmith_key:
        raise RuntimeError(
            "LangSmith tracing is enabled, but LANGSMITH_API_KEY is empty."
        )

    for legacy_name in (
        "LANGSMITH_PROJECT",
        "LANGCHAIN_PROJECT",
        "LANGCHAIN_SESSION",
        "LANGCHAIN_API_KEY",
        "LANGCHAIN_ENDPOINT",
    ):
        os.environ.pop(legacy_name, None)

    # Register one explicit LangChainTracer callback to avoid ambient duplicates.
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["LANGSMITH_API_KEY"] = langsmith_key
    os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
    os.environ["LANGSMITH_AGENT_ID"] = settings.langsmith_agent_id
    os.environ["LANGSMITH_AGENT_ENVIRONMENT"] = settings.langsmith_agent_environment
    os.environ["LANGSMITH_HIDE_INPUTS"] = "true"
    os.environ["LANGSMITH_HIDE_OUTPUTS"] = "true"
    if settings.langsmith_workspace_id:
        os.environ["LANGSMITH_WORKSPACE_ID"] = settings.langsmith_workspace_id

    client = Client(
        api_url=settings.langsmith_endpoint,
        api_key=langsmith_key,
        workspace_id=settings.langsmith_workspace_id,
        hide_inputs=True,
        hide_outputs=True,
    )
    address = agent_address(
        settings.langsmith_agent_id,
        settings.langsmith_agent_environment,
    )
    return client, address


def build_langsmith_tracer(
    client: Client,
    destination: Any,
    classifier_model: str,
    answer_model: str,
) -> LangChainTracer:
    return LangChainTracer(
        client=client,
        address=destination,
        tags=["ticket-router-rag", "account-access-routing"],
        metadata={
            "application": "atlas-ticket-router-rag",
            "classifier_model": classifier_model,
            "answer_model": answer_model,
            "embedding_model": EMBEDDING_MODEL,
            "reranker_model": RERANKER_MODEL,
        },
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
    cached_input_tokens: int = 0,
) -> float | None:
    if input_tokens is None or output_tokens is None:
        return None

    for model_prefix in sorted(MODEL_PRICES, key=len, reverse=True):
        if model == model_prefix or re.fullmatch(
            rf"{re.escape(model_prefix)}-\d{{4}}(?:-\d{{2}}-\d{{2}})?",
            model,
        ):
            input_price, output_price, cached_input_price = MODEL_PRICES[model_prefix]
            cached_input_tokens = min(max(cached_input_tokens, 0), input_tokens)
            return (
                (input_tokens - cached_input_tokens) * input_price
                + cached_input_tokens * cached_input_price
                + output_tokens * output_price
            ) / 1_000_000
    return None


class CostLoggerCallback(BaseCallbackHandler):
    def __init__(
        self,
        model_hint: str,
        log_path: Path = COST_LOG,
        scenario: str | None = None,
    ) -> None:
        super().__init__()
        self.raise_error = True
        self.model_hint = model_hint
        self.log_path = log_path
        self.scenario = scenario
        self.started_at: dict[UUID, float] = {}
        self.started_model: dict[UUID, str] = {}
        self.records: list[dict[str, Any]] = []

    def _record_start(
        self,
        serialized: dict[str, Any],
        run_id: UUID,
        kwargs: dict[str, Any],
    ) -> None:
        self.started_at[run_id] = perf_counter()
        serialized_kwargs = serialized.get("kwargs") or {}
        invocation_params = kwargs.get("invocation_params") or {}
        model = (
            serialized_kwargs.get("model_name")
            or serialized_kwargs.get("model")
            or invocation_params.get("model_name")
            or invocation_params.get("model")
        )
        if model:
            self.started_model[run_id] = str(model)

    def on_llm_start(
        self,
        serialized: dict[str, Any],
        prompts: list[str],
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        self._record_start(serialized, run_id, kwargs)

    def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: list[list[Any]],
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        self._record_start(serialized, run_id, kwargs)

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
        cached_input_tokens = 0

        for generation_group in response.generations:
            for generation in generation_group:
                message = getattr(generation, "message", None)
                usage_metadata = getattr(message, "usage_metadata", None)
                response_metadata = getattr(message, "response_metadata", {}) or {}
                if usage_metadata:
                    input_tokens = usage_metadata.get("input_tokens")
                    output_tokens = usage_metadata.get("output_tokens")
                    token_details = usage_metadata.get("input_token_details") or {}
                    cached_input_tokens = token_details.get("cache_read") or 0
                    model = str(response_metadata.get("model_name") or model)
                    break
            if input_tokens is not None and output_tokens is not None:
                break

        token_usage = llm_output.get("token_usage") or llm_output.get("usage") or {}
        if input_tokens is None:
            input_tokens = token_usage.get(
                "prompt_tokens", token_usage.get("input_tokens")
            )
            prompt_details = token_usage.get("prompt_tokens_details") or {}
            cached_input_tokens = prompt_details.get("cached_tokens") or 0
        if output_tokens is None:
            output_tokens = token_usage.get(
                "completion_tokens", token_usage.get("output_tokens")
            )
        self._write_record(
            run_id=run_id,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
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
            model=self.started_model.get(run_id, self.model_hint),
            input_tokens=None,
            output_tokens=None,
            cached_input_tokens=0,
            status=f"error:{type(error).__name__}",
        )

    def _write_record(
        self,
        *,
        run_id: UUID,
        model: str,
        input_tokens: int | None,
        output_tokens: int | None,
        cached_input_tokens: int,
        status: str,
    ) -> None:
        amount = estimated_cost_usd(
            model, input_tokens, output_tokens, cached_input_tokens
        )
        started = self.started_at.pop(run_id, None)
        self.started_model.pop(run_id, None)
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "run_id": str(run_id),
            "scenario": self.scenario,
            "model": model,
            "input_tokens": input_tokens,
            "cached_input_tokens": cached_input_tokens,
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
                f"scenario={record['scenario'] or 'default'} "
                f"model={record['model']} "
                f"input={record['input_tokens']} "
                f"cached_input={record['cached_input_tokens']} "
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


def build_intent_classifier(model: ChatOpenAI, model_name: str) -> Any:
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                (
                    "Classify the user's support request. Use account_access for "
                    "sign-in, password, MFA, SSO, account recovery, account "
                    "lockout, or permissions/access problems. Use ticket_retrieval "
                    "for every other support topic."
                ),
            ),
            ("human", "{query}"),
        ]
    )
    return (prompt | model.with_structured_output(TicketIntent)).with_config(
        run_name=f"classify-ticket-intent-{model_name}"
    )


def deterministic_output_check(result: dict[str, Any]) -> dict[str, Any]:
    answer = result.get("answer")
    route = result.get("route")
    issues: list[str] = []
    cited_ids: set[str] = set()
    raw_ticket_ids = result.get("retrieved_ticket_ids")

    if isinstance(raw_ticket_ids, (list, tuple)) and all(
        isinstance(ticket_id, (str, int)) for ticket_id in raw_ticket_ids
    ):
        ticket_ids = {str(ticket_id) for ticket_id in raw_ticket_ids}
    else:
        ticket_ids = set()
        issues.append("The retrieved ticket ID list is invalid.")

    if not isinstance(answer, str) or not answer.strip():
        issues.append("The final answer is empty.")
    if route not in ("account_access", "ticket_retrieval"):
        issues.append("The final answer has an unknown route.")
    if isinstance(answer, str):
        cited_ids = set(
            re.findall(r"\bTicket\s+#?(\d+)\b", answer, flags=re.IGNORECASE)
        )
    if route == "account_access" and (ticket_ids or cited_ids):
        issues.append("The account-access answer must not use or cite ticket records.")
    if route == "ticket_retrieval" and ticket_ids:
        if not cited_ids:
            issues.append("The retrieved-ticket answer does not cite a ticket ID.")
        if cited_ids - ticket_ids:
            issues.append("The answer cites ticket IDs that were not retrieved.")

    checked = dict(result)
    if isinstance(answer, str):
        checked["answer"] = answer.strip()
    checked["output_check"] = {
        "passed": not issues,
        "issues": issues,
        "cited_ticket_ids": sorted(cited_ids),
    }
    return checked


def build_ticket_chain(
    classifier: Any,
    generic_answer: Any,
    rag_answer: Any,
    retriever: Any,
    reranker: CrossEncoder,
) -> Any:
    def classify(inputs: dict[str, str]) -> dict[str, str]:
        query = inputs["query"]
        intent = TicketIntent.model_validate(classifier.invoke({"query": query}))
        return {"query": query, "route": intent.route}

    def respond_generically(inputs: dict[str, str]) -> dict[str, Any]:
        answer = generic_answer.invoke({"query": inputs["query"]})
        return {
            "route": "account_access",
            "answer": answer,
            "retrieved_ticket_ids": [],
            "reranker_scores": [],
        }

    def retrieve_and_respond(inputs: dict[str, str]) -> dict[str, Any]:
        query = inputs["query"]
        results = retrieve_and_rerank(query, retriever, reranker)
        ticket_ids = [str(document.metadata["ticket_id"]) for document, _ in results]
        context = format_context(results) or "No matching ticket records were found."
        answer = rag_answer.invoke({"query": query, "context": context})
        return {
            "route": "ticket_retrieval",
            "answer": answer,
            "retrieved_ticket_ids": ticket_ids,
            "reranker_scores": [score for _, score in results],
        }

    classification_step = RunnableLambda(classify).with_config(
        run_name="classify-account-access-intent"
    )
    routing_step = RunnableBranch(
        (
            lambda state: state["route"] == "account_access",
            RunnableLambda(respond_generically).with_config(
                run_name="generate-generic-account-access-answer"
            ),
        ),
        RunnableLambda(retrieve_and_respond).with_config(
            run_name="retrieve-rerank-and-generate-ticket-answer"
        ),
    ).with_config(run_name="route-account-access-or-ticket-retrieval")
    output_check = RunnableLambda(deterministic_output_check).with_config(
        run_name="deterministic-final-answer-check"
    )
    return (classification_step | routing_step | output_check).with_config(
        run_name="ticket-access-router-rag"
    )


def total_estimated_cost(records: list[dict[str, Any]]) -> float | None:
    if not records or any(record["estimated_cost_usd"] is None for record in records):
        return None
    return sum(record["estimated_cost_usd"] for record in records)


def print_scenario_result(
    classifier_model: str,
    result: dict[str, Any],
    estimated_total: float | None,
) -> None:
    print(f"\nClassifier model: {classifier_model}")
    print(f"Route: {result['route']}")
    if result["retrieved_ticket_ids"]:
        print("Relevant tickets:")
        for ticket_id, score in zip(
            result["retrieved_ticket_ids"], result["reranker_scores"], strict=True
        ):
            print(f"- {ticket_id} (reranker score: {score:.3f})")
    print("\nAnswer:")
    print(result["answer"])
    check = result["output_check"]
    status = "PASS" if check["passed"] else "FAIL"
    print(f"Deterministic output check: {status}")
    if check["issues"]:
        print("Check details: " + "; ".join(check["issues"]))
    if estimated_total is None:
        print("Overall estimated cost (classifier + answer): unavailable.")
    else:
        print(
            f"Overall estimated cost (classifier + answer): ${estimated_total:.8f} USD"
        )


def answer_query(
    query: str,
    csv_path: Path,
    settings: Settings,
    classifier_model: str = CHEAP_CLASSIFIER_MODEL,
    compare_classifiers: bool = False,
    expensive_classifier_model: str = EXPENSIVE_CLASSIFIER_MODEL,
    cheap_classifier_model: str = CHEAP_CLASSIFIER_MODEL,
) -> None:
    llm_api_key = api_key_from(settings)
    langsmith_client, destination = configure_langsmith(settings)
    tickets = load_tickets(csv_path)
    vector_store = build_vector_store(tickets)
    print(f"Ingested {len(tickets)} tickets into Chroma (cosine similarity).")

    retriever = vector_store.as_retriever(
        search_type="similarity",
        search_kwargs={"k": min(CANDIDATE_COUNT, len(tickets))},
    )
    print(f"Loading Hugging Face reranker: {RERANKER_MODEL}")
    reranker = CrossEncoder(RERANKER_MODEL)
    answer_model = ChatOpenAI(
        model=settings.llm_model,
        api_key=llm_api_key,
        base_url=settings.llm_base_url,
        temperature=0,
    )
    generic_prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                (
                    "Give a concise, generic support response for an account-access "
                    "question. Do not refer to ticket records or claim to know the "
                    "user's account state. Suggest safe steps such as using the "
                    "official password or MFA recovery flow and contacting the "
                    "organization's IT administrator. Never ask for passwords, "
                    "one-time codes, or recovery secrets."
                ),
            ),
            ("human", "{query}"),
        ]
    )
    rag_prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                (
                    "Answer using only the retrieved support-ticket records. Do not "
                    "invent facts or resolutions. Cite every ticket you rely on as "
                    "'Ticket <id>' and only cite IDs present in the records. If no "
                    "records were found or they do not establish an answer, say so.\n\n"
                    "Retrieved tickets:\n{context}"
                ),
            ),
            ("human", "{query}"),
        ]
    )
    generic_answer = (generic_prompt | answer_model | StrOutputParser()).with_config(
        run_name="generic-account-access-llm"
    )
    rag_answer = (rag_prompt | answer_model | StrOutputParser()).with_config(
        run_name="grounded-ticket-answer-llm"
    )

    classifier_models = (
        [expensive_classifier_model, cheap_classifier_model]
        if compare_classifiers
        else [classifier_model]
    )
    scenario_results: list[tuple[str, float | None]] = []
    for selected_classifier_model in classifier_models:
        classifier_llm = ChatOpenAI(
            model=selected_classifier_model,
            api_key=llm_api_key,
            base_url=settings.llm_base_url,
        )
        classifier = build_intent_classifier(classifier_llm, selected_classifier_model)
        chain = build_ticket_chain(
            classifier,
            generic_answer,
            rag_answer,
            retriever,
            reranker,
        )
        cost_logger = CostLoggerCallback(
            model_hint=selected_classifier_model,
            scenario=selected_classifier_model,
        )
        tracer = build_langsmith_tracer(
            langsmith_client,
            destination,
            selected_classifier_model,
            settings.llm_model,
        )
        try:
            result = chain.invoke(
                {"query": query},
                config={"callbacks": [tracer, cost_logger]},
            )
        finally:
            cost_logger.print_summary()
            langsmith_client.flush(timeout=10)

        scenario_cost = total_estimated_cost(cost_logger.records)
        print_scenario_result(selected_classifier_model, result, scenario_cost)
        scenario_results.append((selected_classifier_model, scenario_cost))

    if compare_classifiers and len(scenario_results) == 2:
        first_cost, second_cost = scenario_results[0][1], scenario_results[1][1]
        print("\nClassifier comparison:")
        if first_cost is None or second_cost is None:
            print(
                "Overall cost comparison unavailable because a call lacked priced usage."
            )
        else:
            difference = first_cost - second_cost
            print(
                f"{scenario_results[0][0]} minus {scenario_results[1][0]}: "
                f"${difference:.8f} USD"
            )
    print(f"\nCost log appended to {COST_LOG}")
    print(
        "LangSmith destination: "
        f"{settings.langsmith_agent_id}/{settings.langsmith_agent_environment}"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Route account-access requests or answer from ticket RAG with "
            "LangSmith tracing."
        )
    )
    parser.add_argument("query", help="Question to ask about the support tickets.")
    parser.add_argument(
        "--csv",
        type=Path,
        default=DEFAULT_CSV,
        help=f"CSV containing id,text columns (default: {DEFAULT_CSV}).",
    )
    parser.add_argument(
        "--classifier-model",
        default=CHEAP_CLASSIFIER_MODEL,
        help=f"Model for the single-run classifier (default: {CHEAP_CLASSIFIER_MODEL}).",
    )
    parser.add_argument(
        "--compare-classifiers",
        action="store_true",
        help=(
            "Run the full query twice to compare classifier costs. This makes "
            "two paid answer-model calls as well."
        ),
    )
    parser.add_argument(
        "--expensive-classifier-model",
        default=EXPENSIVE_CLASSIFIER_MODEL,
        help=f"Comparison model (default: {EXPENSIVE_CLASSIFIER_MODEL}).",
    )
    parser.add_argument(
        "--cheap-classifier-model",
        default=CHEAP_CLASSIFIER_MODEL,
        help=f"Comparison model (default: {CHEAP_CLASSIFIER_MODEL}).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    answer_query(
        args.query,
        args.csv,
        Settings(),
        classifier_model=args.classifier_model,
        compare_classifiers=args.compare_classifiers,
        expensive_classifier_model=args.expensive_classifier_model,
        cheap_classifier_model=args.cheap_classifier_model,
    )


if __name__ == "__main__":
    main()
