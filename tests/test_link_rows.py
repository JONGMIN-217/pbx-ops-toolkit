"""AES·CTI 링크 행: test 결과로 판정하지 않고, 형식을 읽지 못한 status 출력은 원본을 근거로 보여 준다 (사용자 12-28)."""

from pathlib import Path

import pytest

from pbx_ops.report_fill import fields, planner, review

openpyxl = pytest.importorskip("openpyxl")
REAL = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "real"
LIC = (REAL / "test_license.txt").read_text(encoding="utf-8")
TEST = "Port        Mtce Name   Alt. Name        Test No.  Result           Error Code\n\n            VIRT-LNK                     100       PASS\n"
ROWS = {34: "#test license", 39: "#test singnaling-group N, #status trunk-group N", 41: "#test aes link N",
        42: "#test cti-link N", 43: "#test cdr-link primary, #status cdr-link"}


@pytest.fixture
def tpl(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "점검내역"
    for col, v in zip("CDEFGH", ["*", "Item", "Description", "Commend", "Status", "Remark"]):
        ws[f"{col}13"] = v
    for r, cmd in ROWS.items():
        ws[f"C{r}"], ws[f"D{r}"], ws[f"F{r}"] = "A", f"항목 {r}", cmd
    p = tmp_path / "t.xlsx"
    wb.save(p)
    return p


def _build(tpl, *texts):
    plan = planner.plan_report(str(tpl), [("test_license.txt", LIC), *texts])
    return {p.coord: p for p in review.build(plan, fields.scan(str(tpl)))}


@pytest.mark.parametrize("name, coord", [("status_aes_link.txt", "G41"), ("status_aesvcs_link.txt", "G41"),
                                         ("status_aes_interface.txt", "G41"), ("status_aes_cti.txt", "G42"),
                                         ("status_aesvcs_cti_link.txt", "G42"), ("status_cdr_link.txt", "G43"),
                                         ("report_status_aes_link.txt", "G41")])
def test_unreadable_status_output_is_evidence_only(tpl, name, coord):
    by = _build(tpl, (name, "(가상 화면)\n"))
    for c in ("G41", "G42", "G43"):
        assert by[c].category == review.MANUAL and by[c].choice is None  # 읽지 못한 형식
        assert by[c].has_output == (c == coord)
    assert any("(가상 화면)" in e for e in by[coord].evidence)


def test_pass_result_does_not_suggest_ok(tpl):
    by = _build(tpl, ("test_aes_link_1.txt", TEST), ("test_cti_link_1.txt", TEST))
    assert by["G41"].choice is None and by["G42"].choice is None
    assert not by["G41"].has_output and not by["G42"].has_output


def test_form_typo_matches_real_command_file(tpl):
    assert _build(tpl, ("test_signaling_group_1.txt", TEST))["G39"].has_output


def test_license_row_ignores_other_test_results(tpl):
    assert _build(tpl, ("test_aes_link_1.txt", TEST))["G34"].choice == "OK"
    plan = planner.plan_report(str(tpl), [("test_aes_link_1.txt", TEST)])
    lic = next(p for p in review.build(plan, fields.scan(str(tpl))) if p.coord == "G34")
    assert lic.category == review.MANUAL
