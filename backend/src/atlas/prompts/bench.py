"""Run the five-variant Day 10 prompt bench against golden cases."""

import argparse
import asyncio
import hashlib
import json
import logging
import statistics
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from atlas.chat_api import Settings
from atlas.prompts.loader import render_prompt
from atlas.prompts.schemas import TriageDirect, TriageReasoned, response_format

BACKEND_DIR = Path(__file__).resolve().parents[3]
REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DEV = REPO_ROOT / "data" / "golden" / "triage_dev.jsonl"
DEFAULT_HELDOUT = REPO_ROOT / "data" / "golden" / "triage_heldout.jsonl"
DEFAULT_EXAMPLES = REPO_ROOT / "data" / "examples" / "triage_pool.jsonl"
DEFAULT_CACHE = BACKEND_DIR / ".cache" / "lab10_prompt_bench.jsonl"
DEFAULT_REPORT = REPO_ROOT / "RESULTS.md"
MIN_ACCURACY = 0.85
MAX_P50_MS = 2_000
CONCURRENCY = 8
COMPANY = "Acme"
LEVELS = [
    ("urgent", "work stopped for many people"),
    ("high", "one person or one task blocked, with no workaround"),
    ("medium", "degraded or annoying, but work continues"),
    ("low", "a question or a request"),
]
TEAMS = [
    ("network", "VPN, Wi-Fi, DNS, internet"),
    ("identity", "accounts, passwords, MFA, SSO, access rights"),
    ("hardware", "laptops, printers, monitors, peripherals"),
    ("software", "applications: Outlook, Excel, Teams, business apps"),
]
PRICES_PER_MILLION = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4o": (2.50, 10.00),
}
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Case:
    id: str
    split: str
    input: str
    expected: dict[str, Any]


@dataclass(frozen=True)
class Example:
    input: str
    label: str
    output: str


@dataclass(frozen=True)
class Variant:
    name: str
    version: str
    schema: type[BaseModel]
    examples: int = 0


@dataclass(frozen=True)
class CallResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    cost_usd: float


@dataclass(frozen=True)
class BenchRow:
    variant: str
    prompt_id: str
    case_id: str
    valid: int
    correct: int
    ok_severity: int
    ok_team: int
    latency_ms: int
    cost_usd: float
    output_tokens: int


class BenchClient(Protocol):
    async def complete(
        self,
        messages: list[dict[str, str]],
        schema: type[BaseModel],
        prompt_id: str,
        *,
        use_cache: bool = True,
    ) -> CallResult: ...


VARIANTS = [
    Variant("v1 · baseline", "v1", TriageDirect),
    Variant("v2 · + contract", "v2", TriageDirect),
    Variant("v3 · + 3 examples", "v3", TriageDirect, examples=3),
    Variant("v4 · + reasoning", "v4", TriageReasoned),
    Variant("v5 · short", "v5", TriageDirect),
]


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
                raise TypeError(f"{path}:{line_number} must be a JSON object")
            rows.append(row)
    if not rows:
        raise ValueError(f"{path} contains no records")
    return rows


def load_cases(path: Path, split: str) -> list[Case]:
    cases = []
    seen_ids: set[str] = set()
    for line_number, row in enumerate(load_jsonl(path), start=1):
        expected = row.get("expected")
        if (
            row.get("split") != split
            or not isinstance(row.get("id"), str)
            or not isinstance(row.get("input"), str)
            or not isinstance(expected, dict)
            or not isinstance(expected.get("severity"), str)
            or (
                expected.get("team") is not None
                and not isinstance(expected.get("team"), str)
            )
            or "team" not in expected
        ):
            raise ValueError(f"{path}:{line_number} is not a valid {split} triage case")
        if row["id"] in seen_ids:
            raise ValueError(f"{path}:{line_number} duplicates case id {row['id']!r}")
        seen_ids.add(row["id"])
        cases.append(Case(row["id"], split, row["input"], expected))
    return cases


def load_examples(path: Path = DEFAULT_EXAMPLES) -> list[Example]:
    examples = []
    for line_number, row in enumerate(load_jsonl(path), start=1):
        if not all(
            isinstance(row.get(field), str) for field in ("input", "label", "output")
        ):
            raise ValueError(
                f"{path}:{line_number} needs string input, label, and output"
            )
        examples.append(Example(row["input"], row["label"], row["output"]))
    return examples


def ensure_no_leakage(cases: Sequence[Case], examples: Sequence[Example]) -> None:
    overlap = {case.input for case in cases} & {example.input for example in examples}
    if overlap:
        raise ValueError(
            f"Few-shot pool overlaps golden data ({len(overlap)} matching input(s))"
        )


def pick_examples(examples: Sequence[Example], count: int) -> list[Example]:
    if count < 0:
        raise ValueError("example count must be non-negative")
    by_label: dict[str, Example] = {}
    for example in examples:
        by_label.setdefault(example.label, example)
    selected = list(by_label.values())[:count]
    if len(selected) != count:
        raise ValueError(
            f"requested {count} examples but only {len(selected)} distinct labels exist"
        )
    return selected


def build_messages(
    variant: Variant,
    case: Case,
    examples: Sequence[Example],
) -> tuple[list[dict[str, str]], str]:
    variables: dict[str, object] = {
        "company": COMPANY,
        "levels": LEVELS,
        "teams": TEAMS,
        "ticket": case.input,
    }
    if variant.examples:
        system, prompt_id = render_prompt(
            "triage", variant.version, **{**variables, "ticket": ""}
        )
        system = system.replace("<ticket></ticket>", "").strip()
        messages = [{"role": "system", "content": system}]
        for example in pick_examples(examples, variant.examples):
            messages.extend(
                [
                    {
                        "role": "user",
                        "content": f"<ticket>{example.input}</ticket>",
                    },
                    {"role": "assistant", "content": example.output},
                ]
            )
        messages.append({"role": "user", "content": f"<ticket>{case.input}</ticket>"})
        return messages, f"{prompt_id}+examples:k{variant.examples}"

    text, prompt_id = render_prompt("triage", variant.version, **variables)
    return [{"role": "user", "content": text}], prompt_id


def price_for(model: str) -> tuple[float, float]:
    matches = [name for name in PRICES_PER_MILLION if model.startswith(name)]
    if not matches:
        raise KeyError(f"No example price is configured for model {model!r}")
    return PRICES_PER_MILLION[max(matches, key=len)]


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    input_price, output_price = price_for(model)
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


class CachedOpenAI:
    def __init__(
        self,
        client: AsyncOpenAI,
        model: str,
        cache_path: Path = DEFAULT_CACHE,
    ) -> None:
        self.client = client
        self.model = model
        self.cache_path = cache_path
        self.cache: dict[str, CallResult] = {}
        self.cache_hits = 0
        self._write_lock = asyncio.Lock()
        self._load_cache()

    def _load_cache(self) -> None:
        if not self.cache_path.exists():
            return
        with self.cache_path.open(encoding="utf-8") as source:
            for line_number, line in enumerate(source, start=1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    self.cache[row["key"]] = CallResult(**row["result"])
                except (json.JSONDecodeError, KeyError, TypeError) as error:
                    raise ValueError(
                        f"{self.cache_path}:{line_number} is not a valid cache entry"
                    ) from error

    async def complete(
        self,
        messages: list[dict[str, str]],
        schema: type[BaseModel],
        prompt_id: str,
        *,
        use_cache: bool = True,
    ) -> CallResult:
        identity = json.dumps(
            {
                "model": self.model,
                "messages": messages,
                "schema": schema.__name__,
                "prompt_id": prompt_id,
                "temperature": 0,
                "max_tokens": 400,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        key = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        if use_cache and key in self.cache:
            self.cache_hits += 1
            return self.cache[key]

        started = time.perf_counter()
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0,
            max_tokens=400,
            response_format=response_format(schema),
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        if not response.choices:
            raise RuntimeError("The API response did not contain a completion choice")
        if response.usage is None:
            raise RuntimeError("The API response did not include token usage")
        choice = response.choices[0]
        text = choice.message.content or ""
        if choice.finish_reason == "length":
            text = ""
        result = CallResult(
            text=text,
            model=response.model,
            input_tokens=response.usage.prompt_tokens,
            output_tokens=response.usage.completion_tokens,
            latency_ms=latency_ms,
            cost_usd=cost_usd(
                response.model,
                response.usage.prompt_tokens,
                response.usage.completion_tokens,
            ),
        )
        if use_cache:
            self.cache[key] = result
            await self._append_cache(key, result)
        return result

    async def _append_cache(self, key: str, result: CallResult) -> None:
        async with self._write_lock:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            with self.cache_path.open("a", encoding="utf-8", newline="\n") as output:
                output.write(
                    json.dumps(
                        {"key": key, "result": asdict(result)},
                        ensure_ascii=False,
                    )
                    + "\n"
                )


def parse_or_none(schema: type[BaseModel], text: str) -> BaseModel | None:
    try:
        return schema.model_validate_json(text)
    except ValidationError:
        return None


def normalize(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value


def score(result: BaseModel | None, expected: dict[str, Any]) -> dict[str, int]:
    fields = ("severity", "team")
    if result is None:
        return {"valid": 0, "correct": 0, **{f"ok_{key}": 0 for key in fields}}
    field_scores = {
        f"ok_{key}": int(
            normalize(getattr(result, key, None)) == normalize(expected[key])
        )
        for key in fields
    }
    return {
        "valid": 1,
        "correct": int(all(field_scores.values())),
        **field_scores,
    }


async def run(
    client: BenchClient,
    variant: Variant,
    cases: Sequence[Case],
    examples: Sequence[Example],
    *,
    concurrency: int = CONCURRENCY,
) -> list[BenchRow]:
    if not cases:
        raise ValueError("cannot run a benchmark with no cases")
    if concurrency < 1:
        raise ValueError("concurrency must be at least one")
    semaphore = asyncio.Semaphore(concurrency)

    async def run_one(case: Case) -> BenchRow:
        messages, prompt_id = build_messages(variant, case, examples)
        async with semaphore:
            reply = await client.complete(
                messages,
                variant.schema,
                prompt_id,
                use_cache=True,
            )
        parsed = parse_or_none(variant.schema, reply.text)
        scored = score(parsed, case.expected)
        return BenchRow(
            variant=variant.name,
            prompt_id=prompt_id,
            case_id=case.id,
            valid=scored["valid"],
            correct=scored["correct"],
            ok_severity=scored["ok_severity"],
            ok_team=scored["ok_team"],
            latency_ms=reply.latency_ms,
            cost_usd=reply.cost_usd,
            output_tokens=reply.output_tokens,
        )

    return list(await asyncio.gather(*(run_one(case) for case in cases)))


def summary(rows: Sequence[BenchRow]) -> list[dict[str, float | str]]:
    if not rows:
        raise ValueError("cannot summarize an empty benchmark")
    summaries = []
    for name in dict.fromkeys(row.variant for row in rows):
        selected = [row for row in rows if row.variant == name]
        summaries.append(
            {
                "variant": name,
                "accuracy": statistics.mean(row.correct for row in selected),
                "valid": statistics.mean(row.valid for row in selected),
                "severity": statistics.mean(row.ok_severity for row in selected),
                "team": statistics.mean(row.ok_team for row in selected),
                "p50_ms": statistics.median(row.latency_ms for row in selected),
                "cost_per_100": statistics.mean(row.cost_usd for row in selected) * 100,
                "out_tokens": statistics.mean(row.output_tokens for row in selected),
            }
        )
    return summaries


def choose(
    summaries: Sequence[dict[str, float | str]],
    *,
    min_acc: float = MIN_ACCURACY,
    max_p50: float = MAX_P50_MS,
) -> str | None:
    eligible = [
        row
        for row in summaries
        if row["accuracy"] >= min_acc and row["p50_ms"] <= max_p50
    ]
    if not eligible:
        return None
    winner = min(
        eligible,
        key=lambda row: (row["cost_per_100"], -row["accuracy"]),
    )
    return str(winner["variant"])


def verdicts_for_dev(
    rows: Sequence[dict[str, float | str]],
    winner: str,
    *,
    cleared: bool,
) -> dict[str, str]:
    baseline_name = VARIANTS[0].name
    baseline = next(
        (row for row in rows if row["variant"] == baseline_name),
        None,
    )
    lowest_cost = min(float(row["cost_per_100"]) for row in rows)
    verdicts = {}
    for row in rows:
        name = str(row["variant"])
        if name == winner:
            verdicts[name] = "Winner" if cleared else "Fallback; bar not met"
        elif name == baseline_name:
            verdicts[name] = "Starting point"
        elif float(row["p50_ms"]) > MAX_P50_MS:
            verdicts[name] = "Over latency limit"
        elif float(row["accuracy"]) >= MIN_ACCURACY:
            verdicts[name] = "Eligible; not cheapest"
        elif float(row["cost_per_100"]) == lowest_cost:
            verdicts[name] = "Cheapest; misses accuracy bar"
        elif baseline and float(row["accuracy"]) > float(baseline["accuracy"]):
            verdicts[name] = "Improvement; below bar"
        else:
            verdicts[name] = "Below decision bar"
    return verdicts


def markdown_table(
    rows: Sequence[dict[str, float | str]],
    verdicts: dict[str, str],
) -> str:
    columns = (
        ("Variant", "variant"),
        ("Accuracy", "accuracy"),
        ("P50 latency", "p50_ms"),
        ("Cost per 100", "cost_per_100"),
        ("Verdict", "verdict"),
    )
    lines = [
        "| " + " | ".join(label for label, _ in columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for row in rows:
        cells = []
        for _, key in columns:
            if key == "verdict":
                cells.append(verdicts[str(row["variant"])])
                continue
            value = row[key]
            if key == "accuracy":
                cells.append(f"{float(value):.0%}")
            elif key == "p50_ms":
                cells.append(f"{float(value) / 1000:.1f} s")
            elif key == "cost_per_100":
                cells.append(f"${float(value):.2f}")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def diagnostic_table(rows: Sequence[dict[str, float | str]]) -> str:
    columns = (
        ("Variant", "variant"),
        ("Valid", "valid"),
        ("Severity", "severity"),
        ("Team", "team"),
        ("Output tokens", "out_tokens"),
    )
    lines = [
        "| " + " | ".join(label for label, _ in columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for row in rows:
        cells = []
        for _, key in columns:
            value = row[key]
            if key in {"valid", "severity", "team"}:
                cells.append(f"{float(value):.0%}")
            elif key == "out_tokens":
                cells.append(f"{float(value):.1f}")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def results_markdown(
    model: str,
    dev_summary: Sequence[dict[str, float | str]],
    heldout_summary: Sequence[dict[str, float | str]],
    winner: str,
    *,
    cleared: bool,
    prompt_ids: Sequence[str],
) -> str:
    if cleared:
        reason = (
            "The winner clears the dev accuracy and latency bar and is the "
            "cheapest eligible variant. Held-out was scored once for the winner "
            "and baseline only."
        )
    else:
        reason = (
            "No variant cleared the decision bar. The most accurate dev variant "
            "is reported as a fallback; this does not mean the bar was met."
        )
    dev_verdicts = verdicts_for_dev(dev_summary, winner, cleared=cleared)
    heldout_verdicts = {
        str(row["variant"]): (
            "Baseline" if row["variant"] == VARIANTS[0].name else "Selected on dev"
        )
        for row in heldout_summary
    }
    return "\n".join(
        [
            f"# Prompt Bench: triage · {datetime.now(UTC):%Y-%m-%d} · model {model}",
            "",
            "## Dev (20 cases)",
            "",
            markdown_table(dev_summary, dev_verdicts),
            "",
            (
                f"**DECIDE** — Set the bar first: accuracy ≥ {MIN_ACCURACY:.0%}, "
                f"p50 ≤ {MAX_P50_MS / 1000:.1f} s, then choose the cheapest variant "
                "that clears it."
            ),
            "",
            "### Dev diagnostics",
            "",
            diagnostic_table(dev_summary),
            "",
            "## Held-out (10 cases, selected variant and baseline only)",
            "",
            markdown_table(heldout_summary, heldout_verdicts),
            "",
            f"## Winner: {winner}",
            "",
            reason,
            "",
            "Prompt ids: " + ", ".join(sorted(set(prompt_ids))),
            "",
        ]
    )


def write_and_print_results(path: Path, report: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")
    print(report, end="")
    print(f"\nWrote results to {path}")


def api_key_for(settings: Settings) -> tuple[str, str] | None:
    for name, secret in (
        ("ATLAS_LLM_API_KEY", settings.atlas_llm_api_key),
        ("OPENAI_API_KEY", settings.openai_api_key),
    ):
        if secret is not None:
            value = secret.get_secret_value().strip()
            if value:
                return name, value
    return None


async def run_lab(
    dev: Sequence[Case],
    heldout: Sequence[Case],
    examples: Sequence[Example],
    *,
    report_path: Path,
    cache_path: Path,
) -> None:
    settings = Settings()
    key_setting = api_key_for(settings)
    if key_setting is None:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env before running"
        )

    key_name, api_key = key_setting
    print(f"Using API key from {key_name} (value hidden)")
    client = AsyncOpenAI(
        api_key=api_key,
        base_url=settings.llm_base_url,
        timeout=30.0,
        max_retries=2,
    )
    try:
        bench_client = CachedOpenAI(client, settings.llm_model, cache_path)
        print(
            f"Decision rule (set before scoring): accuracy >= {MIN_ACCURACY:.0%}, "
            f"p50 <= {MAX_P50_MS} ms, then lowest cost/100."
        )
        dev_rows: list[BenchRow] = []
        for variant in VARIANTS:
            dev_rows.extend(await run(bench_client, variant, dev, examples))
        dev_summary = summary(dev_rows)

        selected = choose(dev_summary)
        cleared = selected is not None
        if selected is None:
            fallback = max(
                dev_summary,
                key=lambda row: (row["accuracy"], -row["cost_per_100"]),
            )
            selected = str(fallback["variant"])

        heldout_variants = [
            variant
            for variant in VARIANTS
            if variant.name in {selected, VARIANTS[0].name}
        ]
        heldout_rows: list[BenchRow] = []
        for variant in heldout_variants:
            heldout_rows.extend(await run(bench_client, variant, heldout, examples))
        heldout_summary = summary(heldout_rows)

        report = results_markdown(
            settings.llm_model,
            dev_summary,
            heldout_summary,
            selected,
            cleared=cleared,
            prompt_ids=[row.prompt_id for row in dev_rows + heldout_rows],
        )
        write_and_print_results(report_path, report)
        print(f"Cache hits: {bench_client.cache_hits}")
    finally:
        await client.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate five Atlas triage prompt variants on dev and held-out."
    )
    parser.add_argument("--dev", type=Path, default=DEFAULT_DEV)
    parser.add_argument("--heldout", type=Path, default=DEFAULT_HELDOUT)
    parser.add_argument("--examples", type=Path, default=DEFAULT_EXAMPLES)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument(
        "--run",
        action="store_true",
        help="make API calls (up to 120 requests) and write the results report",
    )
    args = parser.parse_args(argv)

    dev = load_cases(args.dev, "dev")
    heldout = load_cases(args.heldout, "heldout")
    examples = load_examples(args.examples)
    if len(dev) != 20 or len(heldout) != 10:
        raise ValueError(
            "Lab 10 expects exactly 20 dev cases and 10 held-out cases; "
            f"found {len(dev)} and {len(heldout)}"
        )
    ensure_no_leakage([*dev, *heldout], examples)
    if not args.run:
        print(
            f"Ready: {len(dev)} dev cases, {len(heldout)} held-out cases, "
            f"{len(examples)} examples, {len(VARIANTS)} variants."
        )
        print("No API call made. Add --run to execute the benchmark.")
        return
    asyncio.run(
        run_lab(
            dev,
            heldout,
            examples,
            report_path=args.report,
            cache_path=args.cache,
        )
    )


if __name__ == "__main__":
    main()
