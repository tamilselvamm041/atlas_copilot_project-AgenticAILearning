import json

from atlas.eval.metrics import context_precision, context_recall, percentile_50
from atlas.eval.retrieval import reciprocal_rank_fusion
from atlas.eval.run_eval import (
    EVAL_SET,
    VERSIONS,
    Lab12,
    Settings,
    load_cases,
    next_fix,
    report_table,
    summarize,
    summarize_by_tag,
    write_report,
)
from atlas.rag import Chunk, Hit


def test_default_judge_is_a_distinct_model_family(monkeypatch):
    monkeypatch.delenv("ATLAS_JUDGE_MODEL", raising=False)
    settings = Settings(_env_file=None)
    assert settings.judge_model == "gpt-4.1-mini"
    assert settings.judge_model != settings.llm_model


def test_context_recall_uses_unique_document_ids():
    hits = [{"doc_id": "kb-1"}, {"doc_id": "kb-1"}, {"doc_id": "kb-9"}]
    assert context_recall(hits, {"kb-1", "kb-5"}) == 0.5
    assert context_recall(hits, set()) is None
    chunk_hit = Hit(Chunk("kb-1:0", "content", {"doc_id": "kb-1"}), 0.9)
    assert context_recall([chunk_hit], {"kb-1"}) == 1.0


def test_context_precision_is_rank_aware():
    first = [{"doc_id": "kb-1"}, {"doc_id": "kb-2"}]
    second = [{"doc_id": "kb-2"}, {"doc_id": "kb-1"}]
    assert context_precision(first, {"kb-1"}) > context_precision(second, {"kb-1"})
    assert context_precision([], set()) == 1.0
    assert context_precision([], {"kb-1"}) == 0.0


def test_p50_is_median_latency():
    assert percentile_50([100, 200, 300]) == 200.0
    assert percentile_50([100, 300]) == 200.0


def test_rrf_rewards_agreement_between_rankings():
    assert reciprocal_rank_fusion(
        [["kb-7", "kb-42", "kb-3"], ["kb-42", "kb-9", "kb-7"]]
    ) == ["kb-42", "kb-7", "kb-9", "kb-3"]


def test_eval_set_has_40_cases_and_known_relevant_documents():
    cases = load_cases(EVAL_SET)
    assert len(cases) == 40
    assert len({case["id"] for case in cases}) == 40
    assert all(case["relevant_ids"] for case in cases)
    assert any(case.get("history") for case in cases)


def test_summary_and_page_39_table_have_every_version():
    rows = [
        {
            "version": version,
            "id": str(index),
            "tags": ["test"],
            "recall": 0.5,
            "precision": 0.4,
            "faithful": 0.9,
            "relevance": 0.8,
            "refused": False,
            "latency_ms": 1400,
        }
        for version in VERSIONS
        for index in range(40)
    ]
    summary = summarize(rows)
    table = report_table(summary)

    assert [item["name"] for item in summary] == list(VERSIONS)
    assert all(item["cases"] == 40 for item in summary)
    assert all(item["scores"]["p50_ms"] == 1400 for item in summary)
    assert "FAITHFUL" in table and "RELEVANCE" in table and "P50" in table
    assert len(summarize_by_tag(rows)) > 0
    assert next_fix(summary).startswith("Tune reranking")


def test_report_writer_saves_measured_table_and_deltas(tmp_path, monkeypatch):
    rows = [
        {
            "version": version,
            "id": str(index),
            "tags": ["test"],
            "recall": 0.5,
            "precision": 0.4,
            "faithful": 0.9,
            "relevance": 0.8,
            "refused": False,
            "latency_ms": 1400,
        }
        for version in VERSIONS
        for index in range(40)
    ]
    report_json = tmp_path / "report.json"
    report_md = tmp_path / "REPORT.md"
    monkeypatch.setattr("atlas.eval.run_eval.REPORT_JSON", report_json)
    monkeypatch.setattr("atlas.eval.run_eval.REPORT_MD", report_md)

    table = write_report(rows)

    saved = report_json.read_text(encoding="utf-8")
    markdown = report_md.read_text(encoding="utf-8")
    assert "FAITHFUL" in table and "P50" in table
    assert len(json.loads(saved)["deltas"]) == 4
    assert "Per-tag retrieval scores" in markdown
    assert "Next fix" in markdown


def test_lab_runs_all_five_versions_without_provider_calls():
    class FakeCompletions:
        def create(self, **kwargs):
            if "response_format" in kwargs:
                text = '{"faithful":0.9,"relevance":0.8}'
            else:
                system = kwargs["messages"][0]["content"].casefold()
                if "rewrite" in system:
                    text = "VPN connection drops"
                elif "hypothetical" in system:
                    text = "VPN adapter MTU adjustment"
                else:
                    text = "Set the VPN MTU to 1400 [1]."
            return type(
                "Response",
                (),
                {
                    "choices": [
                        type(
                            "Choice",
                            (),
                            {"message": type("Message", (), {"content": text})()},
                        )()
                    ]
                },
            )()

    class FakeClient:
        chat = type("Chat", (), {"completions": FakeCompletions()})()

    class FakeStore:
        def __init__(self):
            self.chunks = [
                Chunk("kb-42:0", "VPN drops. Set MTU to 1400.", {"doc_id": "kb-42"})
            ]

        def search(self, question, k=4):
            return [Hit(self.chunks[0], 0.9)][:k]

    class FakeReranker:
        def predict(self, pairs):
            return [1.0] * len(pairs)

    cases = [
        {
            "id": "q-test",
            "question": "And on my home VPN?",
            "history": ["My VPN disconnects at home."],
            "relevant_ids": ["kb-42"],
            "tags": ["follow-up"],
        }
    ]
    evaluator = Lab12(
        cases,
        FakeClient(),
        FakeClient(),
        "answer-model",
        "judge-model",
        FakeStore(),
        FakeReranker(),
    )

    rows = evaluator.run()

    assert [row["version"] for row in rows] == list(VERSIONS)
    assert all(row["recall"] == 1 for row in rows)
    assert all(row["faithful"] == 0.9 for row in rows)
