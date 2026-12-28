import re
import zipfile
from pathlib import Path

import pytest

from pbx_ops.report_fill.cli import main
from pbx_ops.report_fill.xlsx import read_cells, set_cells, sheet_paths

openpyxl = pytest.importorskip("openpyxl")  # 테스트용 양식 생성에만 사용 (도구 자체는 표준 라이브러리만)

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "samples" / "cm_sat" / "real"
VIRTUAL = ROOT / "samples" / "cm_sat" / "virtual"


@pytest.fixture
def template(tmp_path):
    """정기점검 양식과 같은 열 배치의 일반 양식 (고객사 정보 없음)."""
    wb = openpyxl.Workbook()
    wb.active.title = "표지"
    ws = wb.create_sheet("점검내역")
    ws["G9"], ws["H9"] = "고객사", "점검 일자"
    ws["G10"] = "고객사명"
    for col, v in zip("CDEFGH", ["*", "Item", "Description", "Commend", "Status", "Remark"]):
        ws[f"{col}13"] = v
    rows = {
        27: ("U", "Media Gateway (G450)", "Media Gateway 연결 상태확인", "#list media-gateway, #test media-gateway N"),
        28: ("U", "Media Gateway (G450)", "Media Gateway 상태 확인", "#show faluts"),  # 실제 양식의 오타 그대로
        30: ("A", "Alarms", "Service Alarms", "#display alarms"),
        39: ("U", "PBX - Session Manager Link Status", "", "#test singnaling-group N, #status trunk-group N"),
        50: ("A", "Extension", "내선번호 상태 확인", "#status station"),
        52: ("A", "Trunk", "회선 상태 확인", "#list trunk-group N, #status trunk-group N"),
        53: ("A", "COR", "COR 상태 확인", "#list cor"),
    }
    for r, vals in rows.items():
        for col, v in zip("CDEF", vals):
            ws[f"{col}{r}"] = v
    ws["H53"] = "기존 메모"
    ws["G50"].number_format = "@"  # 값 없는 서식 셀
    path = tmp_path / "template.xlsx"
    wb.save(path)
    return path


def test_set_cells_replace_and_insert():
    xml = '<sheetData><row r="5"><c r="C5" s="1"/><c r="G5" s="3"/><c r="J5" t="s"><v>0</v></c></row></sheetData>'
    out = set_cells(xml, {"G5": "정상 <ok> & 확인", "H5": "메모"})
    assert '<c r="G5" s="3" t="inlineStr"><is><t xml:space="preserve">정상 &lt;ok&gt; &amp; 확인</t></is></c>' in out
    # H5 는 G5 와 J5 사이에 들어가야 함
    assert out.index('r="G5"') < out.index('r="H5"') < out.index('r="J5"')


def test_set_cells_missing_row():
    with pytest.raises(ValueError):
        set_cells('<sheetData><row r="1"/></sheetData>', {"A9": "x"})


def test_fill_end_to_end(template, tmp_path, capsys):
    out = tmp_path / "out.xlsx"
    args = ["--template", str(template), "-o", str(out), "--date", "2026-12-09",
            str(REAL / "list_station.txt"), str(REAL / "display_alarms.txt"), str(VIRTUAL / "status_trunk.txt")]
    assert main(args) == 0
    printed = capsys.readouterr().out
    ws = openpyxl.load_workbook(out)["점검내역"]
    # 알람: MAJOR 가 남아 있으면 비우고 화면에 경고
    assert ws["G30"].value is None and ws["H30"].value is None
    assert "MAJOR 알람 PLAT-ALM @ SERVER" in printed
    # 내선: 등록 목록이 없어 IP 단말 등록을 확인하지 못함 → 비움
    assert ws["G50"].value is None and "등록 여부를 확인하지 못함" in printed and ws["H50"].value is None
    # 트렁크(가상 샘플, OOS 포함): 칸 비워 두고 화면에 사유
    assert ws["G52"].value is None
    assert "G52 칸은 비워 둠" in printed and "0001/004" in printed
    assert ws["G39"].value is None  # 시그널링 그룹 행은 건드리지 않음
    assert ws["G53"].value is None and ws["H53"].value == "기존 메모"
    assert ws["H10"].value == "2026-12-09"
    assert ws["G10"].value == "고객사명"


def healthy(tmp_path):
    """실샘플에서 IP 단말과 MAJOR 알람 줄을 뺀 정상 출력."""
    station, alarms = tmp_path / "list_station.txt", tmp_path / "display_alarms.txt"
    lines = (REAL / "list_station.txt").read_text(encoding="utf-8").splitlines()
    ip = {i for i, ln in enumerate(lines) if re.search(r"\bS\d{6}\b", ln)}  # 단말 하나가 두 줄
    station.write_text("\n".join(ln for i, ln in enumerate(lines) if i not in ip and i - 1 not in ip), encoding="utf-8")
    lines = (REAL / "display_alarms.txt").read_text(encoding="utf-8").splitlines()
    alarms.write_text("\n".join(ln for ln in lines if "MAJOR" not in ln), encoding="utf-8")
    return [str(station), str(alarms)]


def test_check_mark_and_remark_option(template, tmp_path):
    out = tmp_path / "out.xlsx"
    main(["--template", str(template), "-o", str(out), "--mark", "check", "--remark",
          *healthy(tmp_path)])
    ws = openpyxl.load_workbook(out)["점검내역"]
    assert ws["G30"].value == "✓" and ws["H30"].value is None  # 알람 Remark 는 항상 비움
    assert ws["G50"].value == "✓" and ws["H50"].value == "내선 7개 (IP 0, 포트 미할당 1)"


def test_other_parts_unchanged(template, tmp_path):
    out = tmp_path / "out.xlsx"
    main(["--template", str(template), "-o", str(out), healthy(tmp_path)[1]])
    a, b = zipfile.ZipFile(template), zipfile.ZipFile(out)
    with zipfile.ZipFile(template) as z:
        target = sheet_paths(z)["점검내역"]
    changed = [n for n in a.namelist() if a.read(n) != b.read(n)]
    assert changed == [target]
    assert a.namelist() == b.namelist()


def test_dry_run_writes_nothing(template, tmp_path, capsys):
    assert main(["--template", str(template), "--dry-run", healthy(tmp_path)[1]]) == 0
    assert "G30: OK" in capsys.readouterr().out
    assert not list(tmp_path.glob("*_작성.xlsx"))


def test_missing_sheet(template, capsys):
    assert main(["--template", str(template), "--sheet", "없는시트", str(REAL / "display_alarms.txt")]) == 1


def test_output_same_as_template_refused(template):
    assert main(["--template", str(template), "-o", str(template), str(REAL / "display_alarms.txt")]) == 1


def test_read_cells_shared_strings(template):
    with zipfile.ZipFile(template) as z:
        cells = read_cells(z, sheet_paths(z)["점검내역"])
    assert cells["F30"] == "#display alarms"


def test_fill_with_fields_and_export_data(template, tmp_path):
    out = tmp_path / "out.xlsx"
    assert main(["--template", str(template), "-o", str(out),
                 str(REAL / "export_data" / "station.txt"), str(REAL / "fields" / "display_alarms.txt")]) == 0
    ws = openpyxl.load_workbook(out)["점검내역"]
    # 형식이 달라도 같은 판정: MAJOR 있음, 등록 목록 없음 → 둘 다 비움
    assert ws["G30"].value is None and ws["G50"].value is None


def test_trunk_row_is_blank_when_no_status_trunk():
    from pathlib import Path

    from pbx_ops.cm_sat import analyze_text
    from pbx_ops.report_fill.fill import Layout, plan_updates

    real = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "real" / "list_trunk_group.txt"
    result = analyze_text(real.read_text(encoding="utf-8"))
    cells = {"F10": "#list trunk-group", "F11": "#display alarms"}
    updates, warns = plan_updates(cells, result, Layout(), mark="OK", with_remark=True)
    assert "G10" not in updates  # 그룹 목록만으로는 정상인지 알 수 없음
    assert any("status trunk 결과가 없어" in w for w in warns)
    assert "G11" not in updates  # 알람 출력 없음 → 건드리지 않음


G450 = ROOT / "samples" / "g450" / "real" / "show_system_mgc_faults.txt"


def test_media_gateway_and_g450_rows(template, tmp_path, capsys):
    out = tmp_path / "out.xlsx"
    assert main(["--template", str(template), "-o", str(out), "--remark",
                 str(REAL / "status_media_gateways.txt"), str(G450)]) == 0
    ws = openpyxl.load_workbook(out)["점검내역"]
    assert ws["G27"].value == "OK" and "게이트웨이 1대" in ws["H27"].value
    assert ws["G28"].value == "OK" and "G450-002" in ws["H28"].value and "고장 없음" in ws["H28"].value
    assert ws["G30"].value is None  # 알람 출력 없음 → 건드리지 않음


def test_g450_only_input_is_accepted(template, tmp_path):
    out = tmp_path / "out.xlsx"
    assert main(["--template", str(template), "-o", str(out), str(G450)]) == 0
    ws = openpyxl.load_workbook(out)["점검내역"]
    assert ws["G28"].value == "OK" and ws["G27"].value is None


def test_g450_fault_leaves_cell_blank():
    from pbx_ops.cm_sat.analyzer import AnalysisResult
    from pbx_ops.report_fill.fill import Layout, plan_updates

    text = G450.read_text(encoding="utf-8")
    bad = text.replace("No Fault Messages", "MAJOR: Media module 1 failure").replace("ALM LED is off", "ALM LED is on")
    assert bad != text
    updates, warns = plan_updates({"F28": "#show faults"}, AnalysisResult(), Layout(), g450_texts=[text, bad])
    assert "G28" not in updates
    assert any("활성 고장 1건" in w for w in warns) and any("G28 칸은 비워 둠" in w for w in warns)


def test_capacity_health_software_rows():
    from pbx_ops.cm_sat.analyzer import analyze_texts
    from pbx_ops.report_fill.fill import Layout, capacity_cell, plan_updates

    names = ("display_capacity.txt", "status_health.txt", "list_configuration_software.txt")
    result = analyze_texts([(n, (REAL / n).read_text(encoding="utf-8")) for n in names])
    tpl = "  U (                 )   A (                  )   Limited (  {}  )"
    cells = {
        "E22": "Status Health", "F22": "#status health", "H22": " ",
        "E35": "License Station ", "F35": "#display capacity", "G35": tpl.format("6000"),
        "E36": "Ip Stations", "F36": "#display capacity", "G36": tpl.format("18000"),
        "E37": "Logged-In ACD Agents", "F37": "#display capacity", "G37": tpl.format(" 42 "),
        "F48": "#list configuration software long",
    }
    updates, warns = plan_updates(cells, result, Layout(), mark="OK", with_remark=True)
    assert updates["G22"] == "OK" and updates["H22"] == "점유율 0%, busy-out 없음"
    assert updates["G35"] == "  U (  22  )   A (  236  )   Limited (  258  )"
    assert updates["G36"] == "  U (  5  )   A (  17995  )   Limited (  18000  )"
    assert "U (  0  )" in updates["G37"]
    assert updates["G48"] == "OK" and updates["H48"].startswith("R020x.02.0.229.0")
    assert any("G35" in w and "6000" in w for w in warns) and not any("G36" in w for w in warns)
    # 이미 숫자를 적은 칸은 그대로
    assert capacity_cell("U ( 10 ) A ( 5 ) Limited ( 15 )", 1, 2, 3) == (None, None)
    assert capacity_cell("", 1, 2, 3)[0] == "  U (  1  )   A (  2  )   Limited (  3  )"


def test_cover_date_replaces_only_existing_dates(tmp_path):
    from pbx_ops.report_fill.fill import excel_serial

    wb = openpyxl.Workbook()
    cover = wb.active
    cover.title = "표지"
    for col, v in zip("EFGH", ["구분", "점검 업체", "확인자", "확인자"]):
        cover[f"{col}30"] = v
    cover["E31"] = "확인일자"
    import datetime as dt
    cover["F31"] = dt.date(2026, 11, 25)
    cover["H31"] = dt.date(2026, 11, 25)
    cover["G31"].number_format = "@"  # 고객이 직접 쓰는 빈 칸
    ws = wb.create_sheet("점검내역")
    ws["H9"], ws["G10"] = "점검 일자", "고객사명"
    for col, v in zip("CDEFGH", ["*", "Item", "Description", "Commend", "Status", "Remark"]):
        ws[f"{col}13"] = v
    ws["C30"], ws["F30"] = "A", "#status health"
    tpl = tmp_path / "t.xlsx"
    wb.save(tpl)
    out = tmp_path / "o.xlsx"
    assert main(["--template", str(tpl), "-o", str(out), "--date", "2026.12.17",
                 str(REAL / "status_health.txt")]) == 0
    got = openpyxl.load_workbook(out)
    c = got["표지"]
    assert c["F31"].value.date() == dt.date(2026, 12, 17) and c["H31"].value.date() == dt.date(2026, 12, 17)
    assert c["G31"].value is None and c["E31"].value == "확인일자"
    assert got["점검내역"]["H10"].value == "2026.12.17" and got["점검내역"]["G30"].value == "OK"
    assert excel_serial("2026-11-25") == 46351 and excel_serial("12/17") is None and excel_serial("2026-02-30") is None


def test_cover_date_unknown_format_skips_cover(template, tmp_path, capsys):
    out = tmp_path / "o.xlsx"
    assert main(["--template", str(template), "-o", str(out), "--date", "12월 17일",
                 str(REAL / "display_alarms.txt")]) == 0
    assert "날짜 형식을 몰라" in capsys.readouterr().out
