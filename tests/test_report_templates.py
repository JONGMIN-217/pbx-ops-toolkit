"""사이트별 양식 등록·입력 칸 목록·양식 보호 (사용자 12-22: 등록 양식은 절대 수정 불가, 정해진 결과 입력만)."""

import os
import stat
import zipfile
from pathlib import Path

import pytest

from pbx_ops.report_fill import fields, guard
from pbx_ops.report_fill.cli import main
from pbx_ops.report_fill.registry import RegistryError, TemplateStore
from pbx_ops.report_fill.templates import main as tmain

openpyxl = pytest.importorskip("openpyxl")
REAL = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "real"


@pytest.fixture
def tpl(tmp_path):
    wb = openpyxl.Workbook()
    cover = wb.active
    cover.title = "표지"
    cover["E31"], cover["F31"], cover["G31"] = "확인일자", 46351, "고객 확인"
    ws = wb.create_sheet("점검내역")
    ws["H9"] = "점검 일자"
    for col, v in zip("CDEFGH", ["*", "Item", "Description", "Commend", "Status", "Remark"]):
        ws[f"{col}13"] = v
    ws["C14"] = "PBX: System Alarms"  # 구분 행 (입력 칸 아님)
    ws["C30"], ws["D30"], ws["E30"], ws["F30"] = "A", "Alarms", "Service Alarms", "#display alarms"
    ws["C35"], ws["D35"], ws["F35"], ws["G35"] = "A", "License", "#display capacity", "  U (   )   A (   )   Limited ( 6000 )"
    ws["C86"] = "Recommendation (점검자 의견)"
    ws["C87"] = "A"  # 의견란 아래는 항목 아님
    cti = wb.create_sheet("CTI_v1")
    cti["G9"], cti["H9"] = "Master", "Slave"
    cti["C10"], cti["F10"], cti["G10"], cti["H10"] = "A", "top -n 1", " IDLE  :   %", " IDLE  :   %"
    cti["C12"], cti["F12"], cti["G12"], cti["G13"] = "A", "df -h", " /data :   % (  /  G)", "      :   % (  /  G)"
    cti["C15"], cti["G15"] = "A", " ¨ 정상 ¨ 장애:"
    p = tmp_path / "양식.xlsx"
    wb.save(p)
    return p


def test_scan_fields(tpl):
    got = {(f.sheet, f.coord): f.kind for f in fields.scan(str(tpl))}
    assert got[("점검내역", "G30")] == "status" and got[("점검내역", "H30")] == "remark"
    assert got[("점검내역", "G35")] == "value" and got[("점검내역", "H10")] == "date"
    assert got[("표지", "F31")] == "date" and ("표지", "G31") not in got
    assert ("점검내역", "G14") not in got and ("점검내역", "G87") not in got
    assert got[("CTI_v1", "G13")] == "value" and got[("CTI_v1", "G15")] == "check" and got[("CTI_v1", "H10")] == "value"
    status = next(f for f in fields.scan(str(tpl)) if f.coord == "G30")
    assert status.choices == ("OK", "✓") and status.label == "Alarms / Service Alarms"


def test_guard_drops_cells_outside_list(tpl, tmp_path):
    allowed = fields.allowed(fields.scan(str(tpl)))
    out = tmp_path / "o.xlsx"
    dropped = guard.guarded_write(str(tpl), str(out), {"점검내역": {"G30": "OK", "D30": "바꿈"}}, allowed)
    assert dropped == ["점검내역!D30"]
    ws = openpyxl.load_workbook(out)["점검내역"]
    assert ws["G30"].value == "OK" and ws["D30"].value == "Alarms"


def test_verify_detects_change_outside_list(tpl, tmp_path):
    from pbx_ops.report_fill.xlsx import sheet_paths, write_copy

    allowed = fields.allowed(fields.scan(str(tpl)))
    out = tmp_path / "bad.xlsx"
    with zipfile.ZipFile(tpl) as z:
        path = sheet_paths(z)["점검내역"]
    write_copy(str(tpl), str(out), path, {"D30": "몰래 바꿈"})  # 보호 없이 쓴 경우
    with pytest.raises(guard.TemplateChanged):
        guard.verify(str(tpl), str(out), allowed)


def test_registry_readonly_and_hash(tpl, tmp_path):
    store = TemplateStore(tmp_path / "store")
    reg = store.register("사이트A", tpl)
    assert reg.field_count > 0 and not os.stat(reg.path).st_mode & stat.S_IWUSR
    assert store.checked_path("사이트A") == reg.path
    with pytest.raises(RegistryError):
        store.register("사이트A", tpl)  # 교체는 명시해야
    os.chmod(reg.path, stat.S_IWUSR | stat.S_IRUSR)
    reg.path.write_bytes(reg.path.read_bytes() + b"x")  # 누가 고침
    with pytest.raises(RegistryError, match="바뀌었습니다"):
        store.checked_path("사이트A")
    store.register("사이트A", tpl, replace=True)
    assert store.checked_path("사이트A")
    with pytest.raises(RegistryError):
        store.register("../밖", tpl)
    store.remove("사이트A")
    assert store.list() == []


def test_cli_site_option(tpl, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    assert tmain(["register", "사이트B", str(tpl)]) == 0
    assert tmain(["fields", "사이트B"]) == 0
    assert "점검내역!G30\t결과(OK/✓)" in capsys.readouterr().out
    out = tmp_path / "r.xlsx"
    assert main(["--site", "사이트B", "-o", str(out), str(REAL / "status_health.txt")]) == 0
    assert out.exists()
    assert main(["--site", "없는사이트", "-o", str(out), str(REAL / "status_health.txt")]) == 1


def test_registry_rename(tpl, tmp_path):
    store = TemplateStore(tmp_path / "store")
    store.register("구이름", tpl)
    store.rename("구이름", "새이름")
    assert store.has("새이름") and not store.has("구이름")
    assert store.get("새이름").original_name == "양식.xlsx" and store.checked_path("새이름")
