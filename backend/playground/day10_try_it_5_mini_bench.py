"""Compare three triage prompts on the Day 10 development golden set."""

import argparse
import asyncio
import json
import statistics
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from day5_chat_roles import Settings, configured_api_key
from day5_cost_caching import cost_usd
from day10_try_it_3_template_version import COMPANY, LEVELS, TEAMS, prompt
from openai import AsyncOpenAI

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CASES = PROJECT_ROOT / "data" / "golden" / "triage_dev.jsonl"
DEFAULT_EXAMPLES = PROJECT_ROOT / "data" / "examples" / "triage_pool.jsonl"
MIN_ACCURACY = 0.85
MAX_P50_MS = 2_000
CONCURRENCY = 8
TRIAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "severity": {
            "type": "string",
            "enum": ["low", "medium", "high", "urgent"],
        },
        "team": {
            "anyOf": [
                {
                    "type": "string",
                    "enum": ["network", "identity", "hardware", "software"],
                },
                {"type": "null"},
            ]
        },
    },
    "required": ["severity", "team"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Case:
    id: str
    input: str
    expected: dict[str, str | None]


@dataclass(frozen=True)
class Variant:
    name: str
    build: Callable[[Case], tuple[list[dict[str, str]], str]]


@dataclass(frozen=True)
class CallResult:
    text: str
    latency_ms: float
    input_tokens: int
    output_tokens: int
    cost: float


@dataclass(frozen=True)
class BenchRow:
    variant: str
    case_id: str
    prompt_id: str
    valid: int
    correct: int
    latency_ms: float
    output_tokens: int
    cost: float


Request = Callable[[list[dict[str, str]], bool], Awaitable[CallResult]]


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{path}:{line_number} is not valid JSON") from error
            if not isinstance(row, dict):
                raise TypeError(f"{path}:{line_number} must contain a JSON object")
            rows.append(row)
    if not rows:
        raise ValueError(f"{path} contains no records")
    return rows


def load_dev_cases(path: Path = DEFAULT_CASES) -> list[Case]:
    cases = []
    seen_ids: set[str] = set()
    for line_number, row in enumerate(load_jsonl(path), start=1):
        expected = row.get("expected")
        if (
            row.get("split") != "dev"
            or not isinstance(row.get("id"), str)
            or not isinstance(row.get("input"), str)
            or not isinstance(expected, dict)
            or not isinstance(expected.get("severity"), str)
            or ("team" not in expected)
            or (
                expected.get("team") is not None
                and not isinstance(expected.get("team"), str)
            )
        ):
            raise ValueError(f"{path}:{line_number} is not a valid dev triage case")
        case_id = row["id"]
        if case_id in seen_ids:
            raise ValueError(f"{path}:{line_number} duplicates case id {case_id!r}")
        seen_ids.add(case_id)
        cases.append(Case(case_id, row["input"], expected))
    return cases


def load_examples(path: Path = DEFAULT_EXAMPLES) -> list[dict[str, str]]:
    rows = load_jsonl(path)
    examples = []
    for index, row in enumerate(rows, start=1):
        if not all(
            isinstance(row.get(field), str)
            for field in ("input", "label", "output")
        ):
            raise ValueError(f"{path}: record {index} needs input, label, and output")
        examples.append(
            {"input": row["input"], "label": row["label"], "output": row["output"]}
        )
    return examples


def choose_examples(
    examples: Sequence[dict[str, str]], count: int
) -> list[dict[str, str]]:
    if count < 0:
        raise ValueError("count must be non-negative")
    by_label: dict[str, dict[str, str]] = {}
    for example in examples:
        by_label.setdefault(example["label"], example)
    selected = list(by_label.values())[:count]
    if len(selected) < count:
        raise ValueError(f"only {len(selected)} distinct example labels are available")
    return selected


def build_variants(examples: Sequence[dict[str, str]]) -> list[Variant]:
    def baseline(case: Case) -> tuple[list[dict[str, str]], str]:
        text, prompt_id = prompt("v1", ticket=case.input)
        return [{"role": "user", "content": text}], prompt_id

    def anatomy(case: Case) -> tuple[list[dict[str, str]], str]:
        text, prompt_id = prompt(
            "v2",
            company=COMPANY,
            levels=LEVELS,
            teams=TEAMS,
            ticket=case.input,
        )
        return [{"role": "user", "content": text}], prompt_id

    def few_shot(case: Case) -> tuple[list[dict[str, str]], str]:
        system, prompt_id = prompt(
            "v2",
            company=COMPANY,
            levels=LEVELS,
            teams=TEAMS,
            ticket="",
        )
        system = system.replace("<ticket></ticket>", "").strip()
        messages = [{"role": "system", "content": system}]
        for example in choose_examples(examples, 3):
            messages.extend(
                [
                    {
                        "role": "user",
                        "content": f"<ticket>{example['input']}</ticket>",
                    },
                    {"role": "assistant", "content": example["output"]},
                ]
            )
        messages.append(
            {"role": "user", "content": f"<ticket>{case.input}</ticket>"}
        )
        return messages, f"{prompt_id}+examples:k3"

    return [
        Variant("v1 · baseline", baseline),
        Variant("v2 · anatomy", anatomy),
        Variant("v2 + 3 examples", few_shot),
    ]


def score_output(text: str, expected: dict[str, str | None]) -> tuple[int, int]:
    try:
        actual = json.loads(text)
    except json.JSONDecodeError:
        return 0, 0
    if (
        not isinstance(actual, dict)
        or not isinstance(actual.get("severity"), str)
        or ("team" not in actual)
        or (
            actual["team"] is not None
            and not isinstance(actual["team"], str)
        )
    ):
        return 0, 0

    normalized = {
        key: value.strip().lower() if isinstance(value, str) else value
        for key, value in actual.items()
        if key in ("severity", "team")
    }
    valid = int(
        normalized.get("severity") in {"low", "medium", "high", "urgent"}
        and normalized.get("team") in {None, "network", "identity", "hardware", "software"}
    )
    correct = int(
        valid == 1
        and normalized["severity"] == expected["severity"].strip().lower()
        and normalized["team"]
        == (
            expected["team"].strip().lower()
            if isinstance(expected["team"], str)
            else None
        )
    )
    return valid, correct


async def run_bench(
    cases: Sequence[Case],
    variants: Sequence[Variant],
    request: Request,
    *,
    use_cache: bool,
    concurrency: int = CONCURRENCY,
) -> list[BenchRow]:
    if not cases or not variants:
        raise ValueError("the bench requires at least one case and one variant")
    if concurrency < 1:
        raise ValueError("concurrency must be at least one")

    semaphore = asyncio.Semaphore(concurrency)

    async def run_one(variant: Variant, case: Case) -> BenchRow:
        messages, prompt_id = variant.build(case)
        async with semaphore:
            result = await request(messages, use_cache)
        valid, correct = score_output(result.text, case.expected)
        return BenchRow(
            variant=variant.name,
            case_id=case.id,
            prompt_id=prompt_id,
            valid=valid,
            correct=correct,
            latency_ms=result.latency_ms,
            output_tokens=result.output_tokens,
            cost=result.cost,
        )

    return list(
        await asyncio.gather(
            *(run_one(variant, case) for variant in variants for case in cases)
        )
    )


def summarize(rows: Sequence[BenchRow]) -> list[dict[str, float | str]]:
    if not rows:
        raise ValueError("cannot summarize an empty bench")
    summaries = []
    for name in dict.fromkeys(row.variant for row in rows):
        current = [row for row in rows if row.variant == name]
        summaries.append(
            {
                "variant": name,
                "accuracy": sum(row.correct for row in current) / len(current),
                "valid": sum(row.valid for row in current) / len(current),
                "p50_ms": statistics.median(row.latency_ms for row in current),
                "cost_per_100": statistics.mean(row.cost for row in current) * 100,
                "out_tokens": statistics.mean(row.output_tokens for row in current),
            }
        )
    return summaries


def choose_winner(
    summaries: Sequence[dict[str, float | str]],
    *,
    min_accuracy: float = MIN_ACCURACY,
    max_p50_ms: float = MAX_P50_MS,
) -> str | None:
    eligible = [
        row
        for row in summaries
        if row["accuracy"] >= min_accuracy and row["p50_ms"] <= max_p50_ms
    ]
    if not eligible:
        return None
    winner = min(
        eligible,
        key=lambda row: (row["cost_per_100"], -row["accuracy"]),
    )
    return str(winner["variant"])


def count_flips(first: Sequence[BenchRow], second: Sequence[BenchRow]) -> int:
    first_results = {(row.variant, row.case_id): row.correct for row in first}
    second_results = {(row.variant, row.case_id): row.correct for row in second}
    if first_results.keys() != second_results.keys():
        raise ValueError("bench runs must contain the same variant and case pairs")
    return sum(first_results[key] != second_results[key] for key in first_results)


def print_summary(summaries: Sequence[dict[str, float | str]]) -> None:
    print(
        f"{'variant':<22} {'accuracy':>9} {'valid':>8} {'p50 ms':>9} "
        f"{'cost/100':>11} {'out tokens':>12}"
    )
    for row in summaries:
        print(
            f"{row['variant']:<22} {row['accuracy']:>8.1%} {row['valid']:>7.1%} "
            f"{row['p50_ms']:>9.0f} ${row['cost_per_100']:>10.4f} "
            f"{row['out_tokens']:>12.1f}"
        )


class CachedOpenAIRequest:
    def __init__(self, client: AsyncOpenAI, model: str) -> None:
        self.client = client
        self.model = model
        self.cache: dict[str, CallResult] = {}

    async def __call__(
        self, messages: list[dict[str, str]], use_cache: bool
    ) -> CallResult:
        cache_key = json.dumps(
            {"model": self.model, "messages": messages},
            ensure_ascii=False,
            sort_keys=True,
        )
        if use_cache and cache_key in self.cache:
            return self.cache[cache_key]

        started = time.perf_counter()
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0,
            max_tokens=120,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "triage",
                    "strict": True,
                    "schema": TRIAGE_SCHEMA,
                },
            },
        )
        latency_ms = (time.perf_counter() - started) * 1000
        text = response.choices[0].message.content
        if text is None:
            raise RuntimeError("The model returned no message content")
        if response.usage is None:
            raise RuntimeError("The API response did not include token usage")
        result = CallResult(
            text=text,
            latency_ms=latency_ms,
            input_tokens=response.usage.prompt_tokens,
            output_tokens=response.usage.completion_tokens,
            cost=cost_usd(
                response.model,
                response.usage.prompt_tokens,
                response.usage.completion_tokens,
            ),
        )
        if use_cache:
            self.cache[cache_key] = result
        return result


async def run_api_bench(cases: Sequence[Case], examples: Sequence[dict[str, str]]) -> None:
    settings = Settings()
    key_setting = configured_api_key(settings)
    if key_setting is None:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env before running"
        )

    key_name, api_key = key_setting
    print(f"Using API key from {key_name} (value hidden)")
    variants = build_variants(examples)
    client = AsyncOpenAI(
        base_url=settings.llm_base_url,
        api_key=api_key,
        timeout=30.0,
        max_retries=2,
    )
    try:
        request = CachedOpenAIRequest(client, settings.llm_model)
        print(
            f"Rule (set before scoring): accuracy >= {MIN_ACCURACY:.0%}, "
            f"p50 <= {MAX_P50_MS} ms; choose lowest cost/100."
        )
        first = await run_bench(cases, variants, request, use_cache=True)
        first_summary = summarize(first)
        print("\nFirst run (cache enabled):")
        print_summary(first_summary)
        print("Winner by rule:", choose_winner(first_summary) or "none met the rule")

        second = await run_bench(cases, variants, request, use_cache=False)
        second_summary = summarize(second)
        print("\nSecond run (cache bypassed):")
        print_summary(second_summary)
        print("Winner by rule:", choose_winner(second_summary) or "none met the rule")
        print(f"{count_flips(first, second)} case results changed between runs.")
    finally:
        await client.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Bench v1, v2, and v2 plus three examples on 20 dev tickets."
    )
    parser.add_argument(
        "--call-api",
        action="store_true",
        help="make up to 120 model requests for two uncached benchmark runs",
    )
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--examples", type=Path, default=DEFAULT_EXAMPLES)
    args = parser.parse_args(argv)
    cases = load_dev_cases(args.cases)
    examples = load_examples(args.examples)
    if len(cases) != 20:
        raise ValueError(f"Try it 5 expects 20 dev cases; found {len(cases)}")
    choose_examples(examples, 3)

    print(f"Loaded {len(cases)} dev tickets and {len(examples)} example-pool records.")
    if not args.call_api:
        print("No model call made. Add --call-api to run both benchmark passes.")
        return
    asyncio.run(run_api_bench(cases, examples))


if __name__ == "__main__":
    main()
