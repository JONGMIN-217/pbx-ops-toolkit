from pathlib import Path

from pbx_ops.cli import main

ROOT = Path(__file__).resolve().parent.parent


def test_usage(capsys):
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "pbx-ops" in out and "sat" in out and "holiday" in out and "report" in out


def test_unknown_command(capsys):
    assert main(["nope"]) == 1


def test_sat_dispatch(capsys):
    assert main(["sat", str(ROOT / "samples/cm_sat/real/display_alarms.txt")]) == 0
    assert "PLAT-ALM" in capsys.readouterr().out


def test_holiday_dispatch(capsys):
    assert main(["holiday", str(ROOT / "samples/holiday/kr_2027.txt")]) == 0
    assert "13줄" in capsys.readouterr().out


def test_subcommand_help_returns_zero(capsys):
    assert main(["report", "--help"]) == 0
    assert "--template" in capsys.readouterr().out


def test_version(capsys):
    assert main(["--version"]) == 0
