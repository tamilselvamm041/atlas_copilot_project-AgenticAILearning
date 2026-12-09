"""Stream a ~150-word answer and report time-to-first-text and usage."""

from time import perf_counter

from openai import OpenAI

from day5_chat_roles import Settings, configured_api_key


PROMPT = "In about 150 words, how should a help desk triage tickets?"


def main() -> None:
    settings = Settings()
    key_setting = configured_api_key(settings)
    if key_setting is None:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env before running"
        )
    _, api_key = key_setting

    client = OpenAI(
        base_url=settings.llm_base_url,
        api_key=api_key,
        timeout=20.0,
        max_retries=2,
    )
    try:
        started = perf_counter()
        first_text_at: float | None = None
        usage = None

        with client.chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": PROMPT}],
            max_tokens=400,
            stream=True,
            stream_options={"include_usage": True},
        ) as stream:
            for chunk in stream:
                if chunk.choices:
                    delta = chunk.choices[0].delta.content
                    if delta:
                        if first_text_at is None:
                            first_text_at = perf_counter()
                        print(delta, end="", flush=True)
                if chunk.usage is not None:
                    usage = chunk.usage

        ended = perf_counter()
        print()
        if first_text_at is None:
            raise RuntimeError("The stream completed without a non-empty text delta")
        if usage is None:
            raise RuntimeError("The stream ended without usage data")

        print(f"Time to first text: {first_text_at - started:.2f}s")
        print(f"Total stream time: {ended - started:.2f}s")
        print("Usage from final chunk:", usage)
    finally:
        client.close()


if __name__ == "__main__":
    main()
