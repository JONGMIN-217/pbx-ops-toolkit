"""승인 방식 입력 (사용자 12-22): 제안 → 작업자 승인 → 승인한 칸만, 정해진 값만."""

from pathlib import Path

import pytest

from pbx_ops.report_fill import fields, planner, review

openpyxl = pytest.importorskip("openpyxl")
ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "samples" / "cm_sat" / "real"
VTM = ROOT / "samples" / "linux" / "virtual" / "vtm_check.txt"


@pytest.fixture
def tpl(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "점검내역"
    ws["H9"], ws["G10"] = "점검 일자", "고객사명"
    for col, v in zip("CDEFGH", ["*", "Item", "Description", "Commend", "Status", "Remark"]):
        ws[f"{col}13"] = v
    for r, (item, cmd) in {17: ("FAN 동작 상태", "NA"), 22: ("Health", "#status health"),
                           30: ("Alarms", "#display alarms")}.items():
        ws[f"C{r}"], ws[f"D{r}"], ws[f"F{r}"] = "A", item, cmd
    v = wb.create_sheet("녹취 점검서")
    v["G9"] = "Master"
    for r, cmd in {10: "top -n 1", 15: "last -F reboot | head -5", 16: "ps -ef | grep -i sql"}.items():
        v[f"C{r}"], v[f"F{r}"] = "A", cmd
    v["G10"] = " IDLE  :      %, BUSY :      %"
    p = tmp_path / "양식.xlsx"
    wb.save(p)
    return p


def _props(tpl):
    texts = [(n, (REAL / n).read_text(encoding="utf-8")) for n in ("status_health.txt", "display_alarms.txt")]
    texts.append(("vtm.txt", VTM.read_text(encoding="utf-8")))
    plan = planner.plan_report(str(tpl), texts, date="2026-12-22")
    found = fields.scan(str(tpl))
    return {(p.sheet, p.coord): p for p in review.build(plan, found)}, fields.allowed(found)


def test_categories_and_evidence(tpl):
    props, _ = _props(tpl)
    health, alarms, fan = props[("점검내역", "G22")], props[("점검내역", "G30")], props[("점검내역", "G17")]
    assert health.category == review.AUTO and health.choice == "OK"
    assert alarms.category == review.CHECK and any("MAJOR" in e for e in alarms.evidence)  # MAJOR 는 하나씩 확인
    assert fan.category == review.MANUAL and fan.choice is None and fan.choices == ["OK", "✓"]
    reboot, db = props[("녹취 점검서", "G15")], props[("녹취 점검서", "G16")]
    assert reboot.category == review.CHECK and any("재기동 2026-11-03" in e for e in reboot.evidence)
    assert db.category == review.AUTO and db.choice == "OK"
    assert ("점검내역", "H22") not in props  # Remark 는 승인 화면에서 다루지 않음


def test_only_approved_cells_written(tpl, tmp_path):
    props, allowed = _props(tpl)
    plist = list(props.values())
    n = review.approve_auto(plist)
    assert n >= 3 and not props[("점검내역", "G30")].approved and not props[("녹취 점검서", "G15")].approved
    fan = props[("점검내역", "G17")]
    fan.select("✓")
    fan.approved = True
    out = tmp_path / "o.xlsx"
    written = review.write(str(tpl), str(out), plist, allowed)
    wb = openpyxl.load_workbook(out)
    ws, vt = wb["점검내역"], wb["녹취 점검서"]
    assert ws["G22"].value == "OK" and ws["G17"].value == "✓" and ws["G30"].value is None
    assert ws["H10"].value == "2026-12-22" and vt["G16"].value == "OK" and vt["G15"].value is None
    assert vt["G10"].value.strip().startswith("IDLE  :  93.8 %")
    assert written == sum(1 for p in plist if p.write_value is not None)


def test_only_fixed_choices(tpl):
    props, _ = _props(tpl)
    with pytest.raises(ValueError):
        props[("점검내역", "G17")].select("정상입니다")  # 직접 입력 불가
    cpu = props[("녹취 점검서", "G10")]
    assert cpu.choices == [cpu.choice]  # 계산한 값 하나뿐


def test_manual_cell_shows_raw_output_by_file_name(tpl, tmp_path):
    from openpyxl import load_workbook

    wb = load_workbook(tpl)
    ws = wb["점검내역"]
    ws["C31"], ws["D31"], ws["F31"] = "A", "Error", "#display errors"
    ws["C44"], ws["D44"], ws["F44"] = "A", "NTP", "#chronyc sources -v"
    wb.save(tpl)
    texts = [("display_errors.txt", "                ERROR REPORT\nError Type  Aux Data\n  (가상 화면)\n"),
             ("shell_chronyc_sources_v.txt", "MS Name/IP address  Stratum Poll\n^* ntp.example  2  6\n")]
    plan = planner.plan_report(str(tpl), texts + [("status_health.txt", (REAL / "status_health.txt").read_text(encoding="utf-8"))])
    props = {(p.sheet, p.coord): p for p in review.build(plan, fields.scan(str(tpl)))}
    err, ntp = props[("점검내역", "G31")], props[("점검내역", "G44")]
    assert err.category == review.MANUAL and err.has_output and err.choice is None  # 판정·자동 승인 없음
    assert any("display_errors.txt" in e for e in err.evidence) and any("ERROR REPORT" in e for e in err.evidence)
    assert ntp.has_output and any("ntp.example" in e for e in ntp.evidence)
    assert review.commend_commands("#test singnaling-group N, #status trunk-group N") == [
        "test signaling-group", "status trunk-group"]  # 양식 오타는 실제 명령으로
