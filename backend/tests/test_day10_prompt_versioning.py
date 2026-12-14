import logging

import pytest
from day10_try_it_3_template_version import LEVELS, TEAMS, prompt, read_first_ticket
from jinja2 import UndefinedError


def test_read_first_ticket_from_csv(tmp_path):
    path = tmp_path / "tickets.csv"
    path.write_text("id,text\n1001,VPN keeps dropping\n1002,Printer is offline\n", encoding="utf-8")

    assert read_first_ticket(path) == ("1001", "VPN keeps dropping")


@pytest.mark.parametrize("version", ["v2", "v3"])
def test_prompt_renders_with_versioned_id_and_logs(version, caplog):
    with caplog.at_level(logging.INFO):
        rendered, prompt_id = prompt(
            version,
            company="Acme",
            levels=LEVELS,
            teams=TEAMS,
            ticket="VPN drops.",
        )

    assert "VPN drops." in rendered
    assert prompt_id.startswith(f"triage@{version}#")
    assert prompt_id in caplog.text


def test_prompt_versions_have_different_ids():
    variables = {
        "company": "Acme",
        "levels": LEVELS,
        "teams": TEAMS,
        "ticket": "VPN drops.",
    }

    _, v2_id = prompt("v2", **variables)
    v3_text, v3_id = prompt("v3", **variables)

    assert v2_id != v3_id
    assert "Examples:" in v3_text


def test_missing_template_variable_raises():
    with pytest.raises(UndefinedError, match="company"):
        prompt("v2", levels=LEVELS, teams=TEAMS, ticket="VPN drops.")
