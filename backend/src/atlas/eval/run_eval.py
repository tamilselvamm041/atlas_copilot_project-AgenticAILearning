"""Run Lab 12's measured RAG comparison and print the Day 12 page-39 table."""

from __future__ import annotations

import argparse
import json
import re
import statistics
import time
from itertools import pairwise
from pathlib import Path
from typing import Any

from openai import OpenAI
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sentence_transformers import CrossEncoder
from tabulate import tabulate

from atlas.eval.metrics import context_precision, context_recall, percentile_50
from atlas.eval.retrieval import HybridIndex, rerank
from atlas.rag import Hit, Store
from atlas.rag import store as atlas_store

BACKEND_ROOT = Path(__file__).resolve().parents[3]
EVAL_SET = BACKEND_ROOT / "eval" / "atlas_rag.jsonl"
REPORT_JSON = BACKEND_ROOT / "eval" / "report.json"
REPORT_MD = BACKEND_ROOT / "eval" / "REPORT.md"
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
VERSIONS = (
    "v1 · dense, k=4",
    "+ hybrid",
    "+ rerank",
    "+ rewrite",
    "+ HyDE",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        extra="ignore",
    )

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
    judge_model: str = Field(
        default="gpt-4.1-mini",
        validation_alias="ATLAS_JUDGE_MODEL",
    )
    judge_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="ATLAS_JUDGE_API_KEY",
    )
    judge_base_url: str | None = Field(
        default=None,
        validation_alias="ATLAS_JUDGE_BASE_URL",
    )


def _secret(*values: SecretStr | None) -> str | None:
    for value in values:
        if value is not None and value.get_secret_value().strip():
            return value.get_secret_value().strip()
    return None


def _client(api_key: str, base_url: str) -> OpenAI:
    return OpenAI(api_key=api_key, base_url=base_url, timeout=60, max_retries=2)


def load_cases(path: Path = EVAL_SET) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Eval set not found: {path}")
    cases = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    ids = [case["id"] for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate case IDs in {path}")
    if len(cases) != 40:
        raise ValueError(f"Lab 12 requires exactly 40 eval cases; found {len(cases)}")
    return cases


class Lab12:
    def __init__(
        self,
        cases: list[dict[str, Any]],
        answer_client: OpenAI,
        judge_client: OpenAI,
        answer_model: str,
        judge_model: str,
        store: Store,
        reranker: Any | None = None,
    ) -> None:
        self.cases = cases
        self.answer_client = answer_client
        self.judge_client = judge_client
        self.answer_model = answer_model
        self.judge_model = judge_model
        self.store = store
        self.chunks = store.chunks
        self.hybrid_index = HybridIndex(self.chunks, store)
        self._reranker = reranker

    @property
    def reranker(self):
        if self._reranker is None:
            self._reranker = CrossEncoder(RERANKER_MODEL)
        return self._reranker

    def _query(self, question: str, history: list[str]) -> str:
        if not history:
            return question
        conversation = "\n".join(history)
        response = self.answer_client.chat.completions.create(
            model=self.answer_model,
            temperature=0,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Rewrite the last message as one standalone knowledge-base "
                        "search query. Preserve exact codes, names, and numbers. "
                        "Return only the query."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Conversation:\n{conversation}\n\nLast message: {question}",
                },
            ],
        )
        rewritten = response.choices[0].message.content
        if not rewritten or not rewritten.strip():
            raise RuntimeError("Query rewrite model returned an empty query")
        return rewritten.strip()

    def _hypothetical(self, question: str, history: list[str]) -> str:
        response = self.answer_client.chat.completions.create(
            model=self.answer_model,
            temperature=0,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Write a short hypothetical IT help article passage that "
                        "could answer the question. Do not claim it is verified."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Conversation: {history}\nQuestion: {question}",
                },
            ],
        )
        hypothetical = response.choices[0].message.content
        if not hypothetical or not hypothetical.strip():
            raise RuntimeError("HyDE model returned an empty passage")
        return hypothetical.strip()

    def retrieve(
        self,
        version: str,
        case: dict[str, Any],
    ) -> tuple[str, list[Hit]]:
        question = case["question"]
        history = case.get("history", [])
        if version == VERSIONS[0]:
            return question, self.store.search(question, k=4)

        query = self._query(question, history) if version in VERSIONS[3:] else question
        if version == VERSIONS[1]:
            return query, self.hybrid_index.hybrid(query, k=4)

        dense_query = (
            self._hypothetical(query, history) if version == VERSIONS[4] else None
        )
        candidates = self.hybrid_index.hybrid(query, k=20, dense_query=dense_query)
        return query, rerank(
            query,
            candidates,
            self.reranker.predict,
            top_n=4,
        )

    def answer(self, case: dict[str, Any], hits: list[Hit]) -> str:
        if not hits:
            return "I can't find this in the knowledge base."
        history = "\n".join(case.get("history", []))
        sources = "\n\n".join(
            f"[{index}] {hit.chunk.text}" for index, hit in enumerate(hits, start=1)
        )
        response = self.answer_client.chat.completions.create(
            model=self.answer_model,
            temperature=0,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are an IT support assistant. Answer using only the "
                        "provided sources and cite claims as [1]. If unsupported, "
                        "say exactly: I can't find this in the knowledge base."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Conversation history:\n{history}\n\n"
                        f"Question: {case['question']}\n\nSources:\n{sources}"
                    ),
                },
            ],
        )
        answer = response.choices[0].message.content
        if not answer or not answer.strip():
            raise RuntimeError("Answer model returned an empty answer")
        return answer.strip()

    def judge(
        self,
        case: dict[str, Any],
        answer: str,
        hits: list[Hit],
    ) -> tuple[float, float]:
        if re.fullmatch(
            r"I can't find this in the knowledge base\.?", answer, re.IGNORECASE
        ):
            return 1.0, 0.0
        contexts = "\n\n".join(hit.chunk.text for hit in hits)
        response = self.judge_client.chat.completions.create(
            model=self.judge_model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Evaluate an IT-support RAG answer. Return JSON with numeric "
                        "keys faithful and relevance, each between 0 and 1. "
                        "Faithful is the fraction of factual claims supported by "
                        "the contexts. Relevance measures whether the answer "
                        "answers the question. Do not reward unsupported details."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Conversation:\n{case.get('history', [])}\n"
                        f"Question:\n{case['question']}\n\nAnswer:\n{answer}\n\n"
                        f"Retrieved contexts:\n{contexts}"
                    ),
                },
            ],
        )
        content = response.choices[0].message.content
        if not content:
            raise RuntimeError("Evaluation judge returned an empty result")
        scores = json.loads(content)
        faithful = float(scores["faithful"])
        relevance = float(scores["relevance"])
        if not 0 <= faithful <= 1 or not 0 <= relevance <= 1:
            raise ValueError("Judge scores must be between 0 and 1")
        return faithful, relevance

    def run(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for version in VERSIONS:
            for case in self.cases:
                started = time.perf_counter()
                query, hits = self.retrieve(version, case)
                answer = self.answer(case, hits)
                faithful, relevance = self.judge(case, answer, hits)
                elapsed_ms = (time.perf_counter() - started) * 1000
                relevant = set(case["relevant_ids"])
                rows.append(
                    {
                        "version": version,
                        "id": case["id"],
                        "tags": case.get("tags", []),
                        "query": query,
                        "hits": [hit.chunk.meta["doc_id"] for hit in hits],
                        "answer": answer,
                        "recall": context_recall(hits, relevant),
                        "precision": context_precision(hits, relevant),
                        "faithful": faithful,
                        "relevance": relevance,
                        "refused": answer.lower().startswith("i can't find this"),
                        "latency_ms": elapsed_ms,
                    }
                )
        return rows


def summarize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    summaries = []
    for version in VERSIONS:
        version_rows = [row for row in rows if row["version"] == version]
        if not version_rows:
            raise ValueError(f"No evaluation rows for {version}")
        summaries.append(
            {
                "name": version,
                "cases": len(version_rows),
                "scores": {
                    key: round(
                        statistics.mean(
                            row[key] for row in version_rows if row[key] is not None
                        ),
                        4,
                    )
                    for key in ("recall", "precision", "faithful", "relevance")
                }
                | {
                    "refusal_rate": round(
                        statistics.mean(row["refused"] for row in version_rows), 4
                    ),
                    "p50_ms": round(
                        percentile_50([row["latency_ms"] for row in version_rows]),
                        2,
                    ),
                },
            }
        )
    return summaries


def summarize_by_tag(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    summaries = []
    tags = sorted({tag for row in rows for tag in row["tags"]})
    for version in VERSIONS:
        for tag in tags:
            tagged_rows = [
                row for row in rows if row["version"] == version and tag in row["tags"]
            ]
            if not tagged_rows:
                continue
            summaries.append(
                {
                    "version": version,
                    "tag": tag,
                    "cases": len(tagged_rows),
                    "recall": round(
                        statistics.mean(
                            row["recall"]
                            for row in tagged_rows
                            if row["recall"] is not None
                        ),
                        4,
                    ),
                    "precision": round(
                        statistics.mean(row["precision"] for row in tagged_rows),
                        4,
                    ),
                }
            )
    return summaries


def next_fix(summary: list[dict[str, Any]]) -> str:
    latest = summary[-1]["scores"]
    weakest = min(
        ("recall", "precision", "faithful", "relevance"),
        key=latest.__getitem__,
    )
    recommendations = {
        "recall": "Improve candidate recall with chunking or broader retrieval before reranking.",
        "precision": "Tune reranking and reduce irrelevant context in the top four.",
        "faithful": "Tighten grounding instructions and citation checks; refuse unsupported claims.",
        "relevance": "Improve follow-up query rewriting and answer relevance to the user question.",
    }
    return recommendations[weakest]


def report_table(summary: list[dict[str, Any]]) -> str:
    headers = ["VERSION", "RECALL", "PRECISION", "FAITHFUL", "RELEVANCE", "P50"]
    table_rows = [
        [
            row["name"],
            f"{row['scores']['recall']:.2f}",
            f"{row['scores']['precision']:.2f}",
            f"{row['scores']['faithful']:.2f}",
            f"{row['scores']['relevance']:.2f}",
            f"{row['scores']['p50_ms'] / 1000:.1f} s",
        ]
        for row in summary
    ]
    return tabulate(table_rows, headers=headers, tablefmt="github")


def write_report(rows: list[dict[str, Any]]) -> str:
    summary = summarize(rows)
    tag_summary = summarize_by_tag(rows)
    table = report_table(summary)
    deltas = []
    for before, after in pairwise(summary):
        deltas.append(
            {
                "from": before["name"],
                "to": after["name"],
                "scores": {
                    key: round(after["scores"][key] - before["scores"][key], 4)
                    for key in (
                        "recall",
                        "precision",
                        "faithful",
                        "relevance",
                        "p50_ms",
                    )
                },
            }
        )
    tag_table = tabulate(
        [
            [
                item["version"],
                item["tag"],
                item["cases"],
                f"{item['recall']:.2f}",
                f"{item['precision']:.2f}",
            ]
            for item in tag_summary
        ],
        headers=["VERSION", "TAG", "CASES", "RECALL", "PRECISION"],
        tablefmt="github",
    )
    recommendation = next_fix(summary)
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(
        json.dumps(
            {
                "summary": summary,
                "deltas": deltas,
                "by_tag": tag_summary,
                "next_fix": recommendation,
                "cases": rows,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    REPORT_MD.write_text(
        "# Lab 12 · RAG Eval Lab\n\n"
        f"Measured on {len(rows) // len(VERSIONS)} cases per version. "
        "Scores are run-specific, not the illustrative values in the Day 12 PDF.\n\n"
        f"{table}\n\n"
        "P50 is end-to-end retrieval, answer-generation, and judge latency. "
        "The evaluation judge is configured separately from the answer model "
        "through `ATLAS_JUDGE_MODEL` (and optional judge API settings).\n\n"
        "## Per-tag retrieval scores\n\n"
        f"{tag_table}\n\n"
        "## Measured deltas\n\n"
        f"```json\n{json.dumps(deltas, indent=2)}\n```\n\n"
        f"## Next fix\n\n{recommendation}\n",
        encoding="utf-8",
    )
    print(table)
    try:
        report_json_path = REPORT_JSON.relative_to(BACKEND_ROOT)
    except ValueError:
        report_json_path = REPORT_JSON
    try:
        report_md_path = REPORT_MD.relative_to(BACKEND_ROOT)
    except ValueError:
        report_md_path = REPORT_MD
    print(f"\nWrote {report_json_path}")
    print(f"Wrote {report_md_path}")
    return table


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit",
        type=int,
        help="Evaluate only the first N cases (smoke run; default runs all 40)",
    )
    args = parser.parse_args()
    settings = Settings()
    answer_key = _secret(settings.atlas_llm_api_key, settings.openai_api_key)
    if answer_key is None:
        raise RuntimeError("Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env.")
    if settings.judge_model.casefold() == settings.llm_model.casefold():
        raise RuntimeError(
            "ATLAS_JUDGE_MODEL must differ from ATLAS_LLM_MODEL; use a different "
            "model family for evaluation."
        )
    judge_key = _secret(settings.judge_api_key) or answer_key
    answer_client = _client(answer_key, settings.llm_base_url)
    judge_client = _client(
        judge_key,
        settings.judge_base_url or settings.llm_base_url,
    )
    cases = load_cases()
    if args.limit is not None:
        if args.limit <= 0:
            raise ValueError("--limit must be greater than zero")
        cases = cases[: args.limit]
    evaluator = Lab12(
        cases,
        answer_client,
        judge_client,
        settings.llm_model,
        settings.judge_model,
        atlas_store,
    )
    try:
        rows = evaluator.run()
        if len(cases) != 40:
            print(f"Smoke run: {len(cases)} of 40 cases; do not treat as final scores.")
        write_report(rows)
    finally:
        answer_client.close()
        if judge_client is not answer_client:
            judge_client.close()


if __name__ == "__main__":
    main()
