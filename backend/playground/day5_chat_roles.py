"""Compare user-only and system-guided ticket summaries and sampling."""

from pathlib import Path

from openai import OpenAI
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]
TICKET = (
    "Payroll system shows the wrong bank account for 40 employees after "
    "yesterday's migration. Salaries run Friday."
)
SYSTEM_RULES = (
    "You summarise IT support tickets. Be factual. "
    "One sentence, max 25 words. No advice."
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_prefix="ATLAS_",
    )

    atlas_llm_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="ATLAS_LLM_API_KEY",
    )
    openai_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="OPENAI_API_KEY",
    )
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str = "https://api.openai.com/v1"


def configured_api_key(settings: Settings) -> tuple[str, str] | None:
    for name, secret in (
        ("ATLAS_LLM_API_KEY", settings.atlas_llm_api_key),
        ("OPENAI_API_KEY", settings.openai_api_key),
    ):
        if secret is not None:
            value = secret.get_secret_value().strip()
            if value:
                return name, value
    return None


def sample(client: OpenAI, model: str, prompt: str, *, temperature: float) -> set[str]:
    answers = set()
    for _ in range(5):
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=40,
            temperature=temperature,
        )
        answer = response.choices[0].message.content
        if answer is None:
            raise RuntimeError("The model returned no text for a sample")
        answers.add(answer.strip())
    return answers


def main() -> None:
    settings = Settings()
    key_setting = configured_api_key(settings)
    if key_setting is None:
        raise RuntimeError(
            "Set ATLAS_LLM_API_KEY or OPENAI_API_KEY in backend/.env before running"
        )
    key_name, api_key = key_setting
    print(f"Loaded API key from {key_name} (value hidden)")

    client = OpenAI(
        base_url=settings.llm_base_url,
        api_key=api_key,
        timeout=20.0,
        max_retries=2,
    )
    try:
        user_only = client.chat.completions.create(
            model=settings.llm_model,
            max_tokens=150,
            messages=[{"role": "user", "content": f"Summarise: {TICKET}"}],
        )
        with_system = client.chat.completions.create(
            model=settings.llm_model,
            max_tokens=150,
            temperature=0,
            messages=[
                {"role": "system", "content": SYSTEM_RULES},
                {"role": "user", "content": TICKET},
            ],
        )

        print("USER ONLY:", user_only.choices[0].message.content)
        print("WITH SYSTEM:", with_system.choices[0].message.content)
        print("finish_reason:", with_system.choices[0].finish_reason)
        print("usage:", with_system.usage)

        prompt = f"One-line summary: {TICKET}"
        for temperature in (0.0, 1.0):
            answers = sample(
                client,
                settings.llm_model,
                prompt,
                temperature=temperature,
            )
            print(f"temperature {temperature:g}: {len(answers)} distinct answer(s)")
            for answer in sorted(answers):
                print(f"  {answer}")
    finally:
        client.close()


if __name__ == "__main__":
    main()
