import pytest
from day10_try_it_3_template_version import prompt_for
from day10_try_it_5_mini_bench import load_dev_cases
from day10_try_it_6_smell_hunt import SMELLS, build_legacy_variants


def test_legacy_v1_remains_smelly_and_v2_fixes_three_targeted_issues():
    case = load_dev_cases()[0]
    variants = build_legacy_variants()
    v1, v2 = variants
    v1_messages, v1_id = v1.build(case)
    v2_messages, v2_id = v2.build(case)

    assert len(SMELLS) >= 3
    assert "IMPORTANT!!!" in v1_messages[0]["content"]
    assert "Severity levels:" not in v1_messages[0]["content"]
    assert "Severity levels:" in v2_messages[0]["content"]
    assert "use null" in v2_messages[0]["content"]
    assert "severity urgent, team network" in v2_messages[0]["content"]
    assert "<ticket>" in v2_messages[0]["content"]
    assert v1_id.startswith("legacy@v1#")
    assert v2_id.startswith("legacy@v2#")
    assert v1_id != v2_id


def test_unknown_prompt_family_or_version_raises():
    with pytest.raises(ValueError, match="Unknown prompt version"):
        prompt_for("legacy", "v9", ticket="test")
    with pytest.raises(ValueError, match="Unknown prompt version"):
        prompt_for("missing", "v1", ticket="test")
