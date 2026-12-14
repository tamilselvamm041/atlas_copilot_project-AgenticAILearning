"""Compare the legacy triage prompt with a new version fixing three prompt smells."""

import argparse
import asyncio
from pathlib import Path

from day5_chat_roles import Settings, configured_api_key
from day10_try_it_3_template_version import COMPANY, LEVELS, TEAMS, prompt_for
from day10_try_it_5_mini_bench import (
    DEFAULT_CASES,
    CachedOpenAIRequest,
    Case,
    Variant,
    load_dev_cases,
    print_summary,
    run_bench,
    summarize,
)
from openai import AsyncOpenAI

SMELLS = (
    "Shouting and repeated urgency markers obscure the actual instructions.",
    "Contradictions conflict: be brief versus explain fully; always assign versus uncertainty.",
    "Negative-only rules say what not to do without a useful decision procedure.",
    "Examples contradict the rules: a broad outage is not urgent; an unknown team is guessed.",
    "The hardware-is-always-high rule conflicts with severity definitions.",
    "Severity labels have no operational definitions.",
    "The ticket is not delimited and the expected JSON fields are not named.",
)


def build_legacy_variants() -> list[Variant]:
    def build(version: str):
        def render(case: Case) -> tuple[list[dict[str, str]], str]:
            text, prompt_id = prompt_for(
                "legacy",
                version,
                company=COMPANY,
                levels=LEVELS,
                teams=TEAMS,
                ticket=case.input,
            )
            return [{"role": "user", "content": text}], prompt_id

        return render

    return [
        Variant("legacy v1", build("v1")),
        Variant("legacy v2", build("v2")),
    ]


async def run_api_bench(cases: list[Case]) -> None:
    settings = Settings()
    key_setting = configured_api_key(settings)
    if key_setting is None:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env before running"
        )

    key_name, api_key = key_setting
    print(f"Using API key from {key_name} (value hidden)")
    client = AsyncOpenAI(
        base_url=settings.llm_base_url,
        api_key=api_key,
        timeout=30.0,
        max_retries=2,
    )
    try:
        request = CachedOpenAIRequest(client, settings.llm_model)
        rows = await run_bench(
            cases,
            build_legacy_variants(),
            request,
            use_cache=True,
        )
        results = summarize(rows)
        print_summary(results)
        baseline = next(row for row in results if row["variant"] == "legacy v1")
        revised = next(row for row in results if row["variant"] == "legacy v2")
        accuracy_change = float(revised["accuracy"]) - float(baseline["accuracy"])
        print(f"Accuracy change: {accuracy_change:+.1%}")
        if accuracy_change > 0:
            print("The revised prompt improved dev-set accuracy.")
        elif accuracy_change < 0:
            print("The revised prompt reduced dev-set accuracy.")
        else:
            print("The revised prompt made no measurable accuracy difference.")
    finally:
        await client.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Inspect prompt smells and bench legacy v1 against v2."
    )
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument(
        "--call-api",
        action="store_true",
        help="make 40 model requests to compare both prompts on the dev set",
    )
    args = parser.parse_args(argv)
    cases = load_dev_cases(args.cases)
    if len(cases) != 20:
        raise ValueError(f"Try it 6 expects 20 dev cases; found {len(cases)}")

    print("Prompt smells in legacy/v1:")
    for smell in SMELLS:
        print(f"- {smell}")
    print(
        "\nlegacy/v2 adds severity definitions, permits a null team when unclear, "
        "and corrects the three examples."
    )
    for variant in build_legacy_variants():
        _, prompt_id = variant.build(cases[0])
        print(f"{variant.name}: {prompt_id}")

    if not args.call_api:
        print("No model call made. Add --call-api to benchmark both versions.")
        return
    asyncio.run(run_api_bench(cases))


if __name__ == "__main__":
    main()
