"""PuTTY(sunt) 로그로 받은 display holiday-table 화면 읽기.

실제 holiday-table sunt 로그는 아직 없음 → 실샘플 화면을 sunt 방식(ESC[r;cH 위치 지정)으로 그린 가상 로그로 시험.
"""

from pathlib import Path

from pbx_ops.collect.screen import log_screens
from pbx_ops.holiday.cli import main
from pbx_ops.holiday.core import parse_table

ROOT = Path(__file__).resolve().parent.parent
REAL_TABLE = ROOT / "samples" / "holiday" / "real" / "display_holiday_table_1.txt"
SAMPLE = ROOT / "samples" / "holiday" / "kr_2027.txt"
SUNT_LOG = ROOT / "samples" / "collect" / "real" / "list_station_sunt.log"
PROMPT = "\x1b[24;1H\x1b[KCommand: "


def _sunt_log(screen_lines: list[str]) -> str:
    """PuTTY 로그 모양: 배너 → ESC c → 위치 지정으로 화면 그림 → 23행 메시지 → 프롬프트 → logoff."""
    out = ["=~=~=~= PuTTY log 2026.12.11 14:40:00 =~=~=~=\r\nlogin as: x\r\n", "\x1bc\x1b[1;24r\x1b[1;1H\x1b[0J",
           PROMPT, "display holiday-table 1\x1b[1;1H\x1b[0J"]
    for r, line in enumerate(screen_lines, 1):
        if line.strip():
            out.append(f"\x1b[{r};1H{line.rstrip()}")
    out += ["\x1b[23;1H\x1b[KCommand successfully completed", PROMPT, "logoff\r\n", "\x1b[1;1H\x1b[0JProceed With Logoff: [n] y\r\n"]
    return "".join(out)


def _real_lines() -> list[str]:
    return [l for l in REAL_TABLE.read_text(encoding="utf-8").splitlines() if not l.startswith("#")]


def test_putty_log_table_parsed():
    number, name, entries = parse_table(_sunt_log(_real_lines()))
    assert (number, name, len(entries)) == ("1", "2024", 11)


def test_putty_log_uses_last_table_screen():
    lines = _real_lines()
    log = _sunt_log(lines) + _sunt_log([l.replace("2024", "2027") for l in lines])
    assert parse_table(log)[1] == "2027"


def test_putty_log_without_table_is_empty():
    assert parse_table(SUNT_LOG.read_text(encoding="utf-8", errors="replace")) == ("", "", [])


def test_real_sunt_log_screens():
    pages = log_screens(SUNT_LOG.read_text(encoding="utf-8", errors="replace"))
    assert any("Ext" in p for p in pages)


def test_cli_current_putty_log(tmp_path, capsys):
    f = tmp_path / "putty.log"
    f.write_text(_sunt_log(_real_lines()), encoding="utf-8")
    assert main([str(SAMPLE), "--current", str(f)]) == 0
    out = capsys.readouterr().out
    assert "Name 2024, 11줄" in out
