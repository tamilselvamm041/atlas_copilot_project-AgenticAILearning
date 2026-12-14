import pytest
from day10_try_it_3_template_version import LEVELS, TEAMS, prompt, read_first_ticket
from day10_try_it_4_budget_prompt import (
    TEMPLATE_TOKEN_LIMIT,
    count_tokens,
    fit_history,
    history_token_count,
    sample_chat,
    split_prompt_parts,
)


def test_fit_history_keeps_newest_complete_turns_in_order():
    turns = [
        {"role": "user", "content": f"old message number {index}"}
        for index in range(30)
    ]
    budget = history_token_count(turns[-5:])

    kept = fit_history(turns, budget)

    assert kept == turns[-5:]
    assert history_token_count(kept) <= budget
    assert kept[-1] == turns[-1]


def test_fit_history_rejects_negative_budget_and_invalid_content():
    with pytest.raises(ValueError, match="non-negative"):
        fit_history([], -1)
    with pytest.raises(TypeError, match="string content"):
        fit_history([{"role": "user"}], 10)


def test_prompt_parts_count_instructions_examples_and_ticket():
    _, ticket = read_first_ticket()
    rendered, _ = prompt(
        "v3",
        company="Acme",
        levels=LEVELS,
        teams=TEAMS,
        ticket=ticket,
    )

    parts = split_prompt_parts(rendered, ticket)

    assert set(parts) == {"instructions", "examples", "ticket"}
    assert "Examples:" in parts["examples"]
    assert parts["ticket"] == ticket
    assert sum(count_tokens(part) for part in parts.values()) > 0


def test_template_fits_size_limit_with_400_character_ticket():
    rendered, _ = prompt(
        "v3",
        company="Acme",
        levels=LEVELS,
        teams=TEAMS,
        ticket="x" * 400,
    )

    assert count_tokens(rendered) <= TEMPLATE_TOKEN_LIMIT


def test_sample_chat_has_30_turns():
    assert len(sample_chat()) == 30
