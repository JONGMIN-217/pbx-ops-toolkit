"""test license 결과 화면 (사내 CM 실출력 12-23) + display errors·list history 행 기준 (사용자 12-23)."""

from pathlib import Path

import pytest

from pbx_ops.cm_sat.analyzer import analyze_texts
from pbx_ops.cm_sat.parsers import testresults
from pbx_ops.cm_sat.preprocess import split_sections
from pbx_ops.report_fill import fields, planner, review

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "samples" / "cm_sat" / "real"
LIC = (REAL / "test_license.txt").read_text(encoding="utf-8")


def test_parse_real_license():
    secs = split_sections(LIC)
    assert [s.command for s in secs] == ["test results"]
    pr = testresults.parse(secs[0].lines)
    assert pr.records == [{"port": "", "mtce": "LIC-ERR", "alt": "", "test_no": 1484, "result": "PASS", "error_code": ""}]
    assert not pr.unparsed
    res = analyze_texts([("t.txt", LIC)])
    assert not res.findings


def test_fail_is_finding():
    bad = LIC.replace("1484      PASS", "1484      FAIL             2000")
    res = analyze_texts([("t.txt", bad)])
    assert res.findings and res.findings[0].target == "LIC-ERR"


def test_screen_with_command_line():
    text = "test license\n                             TEST RESULTS\n" + LIC
    assert analyze_texts([("x", text)]).parsed["test results"].records[0]["result"] == "PASS"


@pytest.fixture
def tpl(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "점검내역"
    for col, v in zip("CDEFGH", ["*", "Item", "Description", "Commend", "Status", "Remark"]):
        ws[f"{col}13"] = v
    for r, (item, cmd) in {30: ("Alarms", "#display alarms"), 31: ("Error", "#display errors"),
                           32: ("History", "#list history"), 34: ("License Status", "#test license")}.items():
        ws[f"C{r}"], ws[f"D{r}"], ws[f"F{r}"] = "A", item, cmd
    p = tmp_path / "t.xlsx"
    wb.save(p)
    return p


def _props(tpl, alarms_text):
    texts = [("test_license.txt", LIC), ("display_alarms.txt", alarms_text)]
    plan = planner.plan_report(str(tpl), texts)
    return plan, {p.coord: p for p in review.build(plan, fields.scan(str(tpl)))}


def test_report_rows_with_major_alarm(tpl):
    plan, props = _props(tpl, (REAL / "display_alarms.txt").read_text(encoding="utf-8"))  # 실샘플: MAJOR 1건
    up = plan.by_sheet["점검내역"]
    assert up["G34"] == "OK" and "G31" not in up and "G32" not in up
    assert props["G34"].category == review.AUTO
    assert props["G31"].category == review.CHECK and any("MAJOR" in e for e in props["G31"].evidence)


def test_report_rows_without_major(tpl):
    import re

    alarms = (REAL / "display_alarms.txt").read_text(encoding="utf-8")
    no_major = re.sub(r"\bMAJOR\b", "MINOR", alarms)
    plan, props = _props(tpl, no_major)
    up = plan.by_sheet["점검내역"]
    assert up["G31"] == "OK" and up["G32"] == "OK" and up["G30"] == "OK"
    assert props["G31"].category == review.AUTO and props["G32"].choice == "OK"
