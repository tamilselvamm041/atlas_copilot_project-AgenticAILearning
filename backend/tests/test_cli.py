import pytest

from atlas.cli import main

def test_version_prints_and_exits(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    assert out.startswith("atlas ")