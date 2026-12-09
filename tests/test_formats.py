"""다중 형식(screen capture / export fields / export data) 실샘플 테스트."""

from pathlib import Path

import pytest

from pbx_ops.cm_sat import analyze_text
from pbx_ops.cm_sat.analyzer import analyze_texts
from pbx_ops.cm_sat.cli import main as sat_main
from pbx_ops.cm_sat.formats import detect_format, guess_fields_command, parse_export_data, parse_fields
from pbx_ops.cm_sat.rules import RuleOptions
from pbx_ops.holiday.core import parse_table

REAL = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "real"
HOLIDAY_SCREEN = Path(__file__).resolve().parent.parent / "samples" / "holiday" / "real" / "display_holiday_table_1.txt"


def _r(rel):
    return (REAL / rel).read_text(encoding="utf-8")


@pytest.mark.parametrize("rel,fmt", [
    ("list_station.txt", "screen"),
    ("display_alarms.txt", "screen"),
    ("fields/list_station.txt", "fields"),
    ("fields/display_alarms.txt", "fields"),
    ("fields/display_holiday_table_1.txt", "fields"),
    ("export_data/station.txt", "export_data"),
])
def test_detect_format(rel, fmt):
    assert detect_format(_r(rel)) == fmt


def test_guess_command_without_filename():
    for rel, cmd in [("fields/list_station.txt", "list station"), ("fields/display_alarms.txt", "display alarms"),
                     ("fields/display_holiday_table_1.txt", "display holiday-table")]:
        assert parse_fields(_r(rel)).command == cmd  # 파일 이름 힌트 없이 내용으로 판별


def test_filename_hint_wins():
    assert guess_fields_command([["1", "x"]], "report_display_alarm.txt") == "display alarms"


def test_fields_station_same_as_screen():
    screen = analyze_text(_r("list_station.txt")).parsed["list station"].records
    fields = analyze_text(_r("fields/list_station.txt")).parsed["list station"].records
    assert fields == screen


def test_fields_alarms_same_as_screen():
    screen = analyze_text(_r("display_alarms.txt")).parsed["display alarms"].records
    fields = analyze_text(_r("fields/display_alarms.txt")).parsed["display alarms"].records
    assert len(fields) == len(screen) == 23
    keys = ("port", "maint", "alt", "type", "svc_state", "ack", "alarmed", "resolved", "active")
    assert [{k: r[k] for k in keys} for r in fields] == [{k: r[k] for k in keys} for r in screen]


def test_fields_findings_same_as_screen():
    opts = RuleOptions(all_alarms=True)
    a = analyze_texts([("s", _r("list_station.txt")), ("a", _r("display_alarms.txt"))], opts=opts)
    b = analyze_texts([("s", _r("fields/list_station.txt")), ("a", _r("fields/display_alarms.txt"))], opts=opts)
    assert [f.as_row() for f in a.findings] == [f.as_row() for f in b.findings]


def test_export_data_station():
    pr = parse_export_data(_r("export_data/station.txt"))
    assert pr.command == "list station" and len(pr.records) == 25 and not pr.unparsed
    by = {r["ext"]: r for r in pr.records}
    assert by["5005"]["port"] == "S000007" and by["5005"]["name"] == "User 01" and by["5005"]["type"] == "9611"
    assert by["5018"]["hunt_to"] == "5009"
    assert by["5005"]["extra"]["Native Name"] == "사용자01"
    assert by["5005"]["extra"]["Coverage Path 1"] == "9001"


def test_export_data_matches_screen_core_fields():
    screen = {r["ext"]: r for r in analyze_text(_r("list_station.txt")).parsed["list station"].records}
    data = {r["ext"]: r for r in analyze_text(_r("export_data/station.txt")).parsed["list station"].records}
    assert set(screen) == set(data)
    for ext, r in screen.items():
        assert (data[ext]["port"], data[ext]["type"], data[ext]["hunt_to"]) == (r["port"], r["type"], r["hunt_to"])


def test_mixed_formats_cross_reference():
    # export data(station) + fields(alarms) 를 같이 넣어도 알람에 내선 이름이 붙음
    r = analyze_texts([("station", _r("export_data/station.txt")), ("alarm", _r("fields/display_alarms.txt"))],
                      opts=RuleOptions(all_alarms=True))
    assert any(f.target == "DIG-IP-S @ S000051 (내선 5016 User 11)" for f in r.findings)
    assert [fmt for _, fmt, _ in r.formats] == ["export_data", "fields"]


def test_holiday_fields_same_as_screen():
    a = parse_table(HOLIDAY_SCREEN.read_text(encoding="utf-8"))
    b = parse_table(_r("fields/display_holiday_table_1.txt"))
    assert a[0] == b[0] == "1" and a[1] == b[1] == "2024"
    assert [(e.start, e.end) for e in a[2]] == [(e.start, e.end) for e in b[2]]


def test_cli_with_fields_files(capsys):
    assert sat_main([str(REAL / "fields/list_station.txt"), str(REAL / "fields/display_alarms.txt")]) == 0
    out = capsys.readouterr().out
    assert "PLAT-ALM @ SERVER" in out and "`list station` 25건" in out
