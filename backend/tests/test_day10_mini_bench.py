import asyncio
import json

import pytest
from day10_try_it_5_mini_bench import (
    BenchRow,
    CallResult,
    build_variants,
    choose_examples,
    choose_winner,
    count_flips,
    load_dev_cases,
    load_examples,
    run_bench,
    score_output,
    summarize,
)


def test_loads_twenty_dev_cases_and_example_pool():
    cases = load_dev_cases()
    examples = load_examples()

    assert len(cases) == 20
    assert len(examples) == 6
    assert cases[0].id == "t01"


def test_prompt_variants_use_baseline_anatomy_and_three_examples():
    examples = load_examples()
    variants = build_variants(examples)
    case = load_dev_cases()[0]

    baseline, anatomy, few_shot = variants
    baseline_messages, baseline_id = baseline.build(case)
    anatomy_messages, _ = anatomy.build(case)
    few_shot_messages, few_shot_id = few_shot.build(case)

    assert len(variants) == 3
    assert baseline_id.startswith("triage@v1#")
    assert "Severity levels:" in anatomy_messages[0]["content"]
    assert len(few_shot_messages) == 8
    assert few_shot_id.endswith("+examples:k3")
    assert "Examples:" not in baseline_messages[0]["content"]


def test_choose_examples_uses_distinct_labels_and_rejects_short_pool():
    examples = load_examples()

    selected = choose_examples(examples, 3)

    assert len({example["label"] for example in selected}) == 3
    with pytest.raises(ValueError, match="distinct example labels"):
        choose_examples(examples[:1], 2)


def test_score_output_counts_invalid_and_exact_field_matches():
    expected = {"severity": "high", "team": "network"}

    assert score_output('{"severity":" HIGH ","team":"Network"}', expected) == (1, 1)
    assert score_output('{"severity":"critical","team":"network"}', expected) == (0, 0)
    assert score_output("not json", expected) == (0, 0)


def test_summary_and_winner_apply_accuracy_latency_and_cost_rule():
    summaries = [
        {
            "variant": "cheap",
            "accuracy": 0.9,
            "valid": 1.0,
            "p50_ms": 1900.0,
            "cost_per_100": 0.01,
            "out_tokens": 40.0,
        },
        {
            "variant": "too-slow",
            "accuracy": 1.0,
            "valid": 1.0,
            "p50_ms": 2100.0,
            "cost_per_100": 0.001,
            "out_tokens": 40.0,
        },
        {
            "variant": "too-inaccurate",
            "accuracy": 0.8,
            "valid": 1.0,
            "p50_ms": 1000.0,
            "cost_per_100": 0.001,
            "out_tokens": 40.0,
        },
    ]

    assert choose_winner(summaries) == "cheap"
    assert choose_winner(summaries, min_accuracy=1.0) is None


def test_run_bench_scores_rows_and_counts_flips():
    case = load_dev_cases()[0]
    expected = json.dumps(case.expected)
    variant = build_variants(load_examples())[1]
    calls = []

    async def request(messages, use_cache):
        calls.append(use_cache)
        return CallResult(expected, 100.0, 30, 12, 0.0001)

    first = asyncio.run(
        run_bench([case], [variant], request, use_cache=True, concurrency=1)
    )
    second = [
        BenchRow(
            variant=first[0].variant,
            case_id=first[0].case_id,
            prompt_id=first[0].prompt_id,
            valid=0,
            correct=0,
            latency_ms=105.0,
            output_tokens=10,
            cost=0.0001,
        )
    ]

    assert first[0].correct == 1
    assert summarize(first)[0]["accuracy"] == 1.0
    assert calls == [True]
    assert count_flips(first, second) == 1
