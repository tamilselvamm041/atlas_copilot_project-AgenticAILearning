import asyncio
import json
from types import SimpleNamespace

import pytest
from jinja2 import UndefinedError

from atlas.prompts.bench import (
    DEFAULT_DEV,
    DEFAULT_EXAMPLES,
    DEFAULT_HELDOUT,
    VARIANTS,
    CachedOpenAI,
    CallResult,
    build_messages,
    choose,
    ensure_no_leakage,
    load_cases,
    load_examples,
    parse_or_none,
    results_markdown,
    run,
    score,
    summary,
    write_and_print_results,
)
from atlas.prompts.loader import render_prompt
from atlas.prompts.schemas import TriageDirect, TriageReasoned, response_format


def test_loads_twenty_dev_and_ten_heldout_and_prevents_example_leakage():
    dev = load_cases(DEFAULT_DEV, "dev")
    heldout = load_cases(DEFAULT_HELDOUT, "heldout")
    examples = load_examples(DEFAULT_EXAMPLES)

    assert len(dev) == 20
    assert len(heldout) == 10
    assert len(examples) == 6
    ensure_no_leakage([*dev, *heldout], examples)


def test_all_five_versions_render_and_v3_builds_few_shot_messages():
    case = load_cases(DEFAULT_DEV, "dev")[0]
    examples = load_examples(DEFAULT_EXAMPLES)

    built = [build_messages(variant, case, examples) for variant in VARIANTS]

    assert all(
        messages and prompt_id.startswith("triage@v") for messages, prompt_id in built
    )
    assert len(built[2][0]) == 8
    assert "reasoning" in built[3][0][0]["content"]
    assert built[0][1].startswith("triage@v1#")


def test_strict_template_requires_variables():
    with pytest.raises(UndefinedError):
        render_prompt("triage", "v2")


def test_reasoning_schema_orders_reasoning_before_classification_fields():
    schema = response_format(TriageReasoned)["json_schema"]["schema"]

    assert list(schema["properties"]) == ["reasoning", "severity", "team"]
    assert schema["required"] == ["reasoning", "severity", "team"]
    assert schema["additionalProperties"] is False


def test_invalid_output_scores_zero_and_valid_output_scores_by_field():
    expected = {"severity": "high", "team": "network"}
    invalid = parse_or_none(TriageDirect, "not json")
    valid = parse_or_none(
        TriageDirect,
        '{"severity":"high","team":"network"}',
    )

    assert score(invalid, expected) == {
        "valid": 0,
        "correct": 0,
        "ok_severity": 0,
        "ok_team": 0,
    }
    assert score(valid, expected) == {
        "valid": 1,
        "correct": 1,
        "ok_severity": 1,
        "ok_team": 1,
    }


def test_choose_obeys_accuracy_latency_then_cost_rule():
    results = [
        {
            "variant": "lowest-cost-but-slow",
            "accuracy": 1.0,
            "p50_ms": 2200,
            "cost_per_100": 0.001,
        },
        {
            "variant": "eligible",
            "accuracy": 0.85,
            "p50_ms": 2000,
            "cost_per_100": 0.02,
        },
        {
            "variant": "cheaper-eligible",
            "accuracy": 0.9,
            "p50_ms": 1500,
            "cost_per_100": 0.01,
        },
    ]

    assert choose(results) == "cheaper-eligible"
    assert choose(results, min_acc=1.0) is None


def test_run_bench_uses_same_cases_and_summarizes_field_metrics():
    case = load_cases(DEFAULT_DEV, "dev")[0]
    examples = load_examples(DEFAULT_EXAMPLES)

    class FakeClient:
        async def complete(self, messages, schema, prompt_id, *, use_cache=True):
            output = json.dumps(case.expected)
            return CallResult(output, "fake", 12, 8, 10, 0.0001)

    rows = asyncio.run(run(FakeClient(), VARIANTS[0], [case], examples))
    result = summary(rows)[0]

    assert rows[0].correct == 1
    assert result["accuracy"] == 1.0
    assert result["severity"] == 1.0
    assert result["team"] == 1.0


def test_cached_client_reuses_results_on_disk(tmp_path):
    class FakeCompletions:
        calls = 0

        async def create(self, **kwargs):
            self.calls += 1
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content='{"severity":"high","team":"network"}'
                        ),
                        finish_reason="stop",
                    )
                ],
                usage=SimpleNamespace(prompt_tokens=12, completion_tokens=8),
                model="gpt-4o-mini",
            )

    completions = FakeCompletions()
    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    cache_path = tmp_path / "cache.jsonl"

    async def calls():
        cached = CachedOpenAI(fake_client, "gpt-4o-mini", cache_path)
        first = await cached.complete(
            [{"role": "user", "content": "ticket"}],
            TriageDirect,
            "triage@v2#hash",
        )
        reloaded = CachedOpenAI(fake_client, "gpt-4o-mini", cache_path)
        second = await reloaded.complete(
            [{"role": "user", "content": "ticket"}],
            TriageDirect,
            "triage@v2#hash",
        )
        return first, second

    first, second = asyncio.run(calls())

    assert first == second
    assert completions.calls == 1
    assert cache_path.exists()


def test_report_matches_image_summary_and_is_written_and_printed(tmp_path, capsys):
    baseline = {
        "variant": "v1 · baseline",
        "accuracy": 0.63,
        "valid": 0.9,
        "severity": 0.7,
        "team": 0.7,
        "p50_ms": 900.0,
        "cost_per_100": 0.04,
        "out_tokens": 40.0,
    }
    winner = {
        "variant": "v3 · + 3 examples",
        "accuracy": 0.87,
        "valid": 1.0,
        "severity": 0.9,
        "team": 0.9,
        "p50_ms": 1000.0,
        "cost_per_100": 0.07,
        "out_tokens": 50.0,
    }
    report = results_markdown(
        "gpt-4o-mini",
        [baseline, winner],
        [baseline, winner],
        "v3 · + 3 examples",
        cleared=True,
        prompt_ids=["triage@v1#abc", "triage@v3#def"],
    )
    output_path = tmp_path / "RESULTS.md"

    write_and_print_results(output_path, report)
    terminal = capsys.readouterr().out

    assert output_path.read_text(encoding="utf-8") == report
    assert report in terminal
    assert "| Variant | Accuracy | P50 latency | Cost per 100 | Verdict |" in report
    assert "| v1 · baseline | 63% | 0.9 s | $0.04 | Starting point |" in report
    assert "| v3 · + 3 examples | 87% | 1.0 s | $0.07 | Winner |" in report
    assert "**DECIDE**" in report
