"""test 명령 행(SM·AES·CTI·CDR Link)의 승인 제안. 화면은 test license 실출력과 같은 형식의 가상 결과."""

from pathlib import Path

import pytest

from pbx_ops.report_fill import fields, planner, review

openpyxl = pytest.importorskip("openpyxl")
REAL = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "real"
LIC = (REAL / "test_license.txt").read_text(encoding="utf-8")
HEAD = "Port        Mtce Name   Alt. Name        Test No.  Result           Error Code\n\n"
ROWS = {34: "#test license", 39: "#test singnaling-group N, #status trunk-group N", 41: "#test aes link N",
        42: "#test cti-link N", 43: "#test cdr-link primary, #status cdr-link"}


def _screen(*results):  # 가상: Mtce Name 은 임의 값
    return HEAD + "".join(f"            VIRT-LNK                     {100 + i}       {r}\n" for i, r in enumerate(results))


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


def _build(tpl, texts):
    plan = planner.plan_report(str(tpl), texts)
    props = review.build(plan, fields.scan(str(tpl)))
    return plan, props, {p.coord: p for p in props}


def test_all_pass_is_suggested_but_not_bulk_approved(tpl):
    plan, props, by = _build(tpl, [("test_aes_link_1.txt", _screen("PASS", "PASS"))])
    aes = by["G41"]
    assert aes.category == review.CHECK and aes.choice == "OK"
    assert aes.evidence[0] == "test_aes_link_1.txt: 시험 2건 모두 PASS"
    assert review.approve_auto(props) == 0 and not plan.by_sheet  # 자동 채우기·일괄 승인 대상 아님
    assert by["G42"].category == review.MANUAL  # 다른 행에는 영향 없음
    assert by["G34"].category == review.MANUAL  # test license 결과가 없음


def test_not_pass_leaves_blank(tpl):
    _, _, by = _build(tpl, [("test_cti-link_1.txt", _screen("PASS", "FAIL             1007"))])
    cti = by["G42"]
    assert cti.category == review.CHECK and cti.choice is None
    assert any("VIRT-LNK 101 FAIL (Error Code 1007)" in e for e in cti.evidence)


def test_unread_line_leaves_blank(tpl):
    _, _, by = _build(tpl, [("test_aes_link_1.txt", _screen("PASS", "NO BOARD"))])
    assert by["G41"].choice is None and any("읽지 못한 줄 1개" in e for e in by["G41"].evidence)


def test_form_typo_and_other_command(tpl):
    _, _, by = _build(tpl, [("test_signaling_group_1.txt", _screen("PASS")), ("test_cdr_link_primary.txt", _screen("PASS"))])
    assert by["G39"].choice == "OK" and any("status trunk-group" in e for e in by["G39"].evidence)
    assert by["G43"].choice == "OK" and any("status cdr-link" in e for e in by["G43"].evidence)


def test_every_file_must_pass(tpl):
    _, _, by = _build(tpl, [("test_aes_link_1.txt", _screen("PASS")), ("test_aes_link_2.txt", _screen("ABORT"))])
    assert by["G41"].choice is None


def test_license_row_unchanged(tpl):
    _, _, by = _build(tpl, [("test_license.txt", LIC), ("test_aes_link_1.txt", _screen("FAIL"))])
    assert by["G34"].category == review.AUTO and by["G34"].choice == "OK"
    assert by["G41"].choice is None
