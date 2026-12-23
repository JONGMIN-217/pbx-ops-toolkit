"""CTI(Astra) 점검서 시트 채우기 — Master 는 값·IP, Slave 는 체크만 (사용자 12-21)."""

from pathlib import Path

import pytest

from pbx_ops.report_fill import cti
from pbx_ops.report_fill.cli import main

openpyxl = pytest.importorskip("openpyxl")

ROOT = Path(__file__).resolve().parent.parent
MPRC = (ROOT / "samples/astra/real/astramprc.txt").read_text(encoding="utf-8")
RES = (ROOT / "samples/linux/real/astra_top_free_df.txt").read_text(encoding="utf-8")

BOX = ('<r><t xml:space="preserve"> </t></r><r><rPr><rFont val="Wingdings"/><charset val="2"/></rPr><t>¨</t></r>'
       '<r><t xml:space="preserve"> {0} </t></r><r><rPr><rFont val="Wingdings"/><charset val="2"/></rPr><t>¨</t></r>'
       '<r><t xml:space="preserve"> 장애:</t></r>')
ACTIVE = '<r><rPr><rFont val="Wingdings"/></rPr><t>¨</t></r><r><t xml:space="preserve"> Active [              ]</t></r>'
STANDBY = '<r><rPr><rFont val="Wingdings"/></rPr><t>¨</t></r><r><t xml:space="preserve"> Standby</t></r>'


def _cells():
    cells = {"G9": "Master", "H9": "Slave",
             "F10": "top -n 1", "G10": " IDLE  :      %, BUSY :      %", "H10": " IDLE  :      %, BUSY :      %",
             "F11": "free -h", "G11": " TOTAL :      G, USED :      G",
             "F12": "df -h   (Use)", "G12": " /data :      % (   /   G)", "G13": " /log  :      % (   /   G)",
             "G14": "       :      % (   /   G)",
             "F15": "[cd bin]\n./astractl.sh status alink", "G15": " ¨ 정상 ¨ 장애:", "H15": " ¨ 정상 ¨ 장애:",
             "F19": "[cd bin]\n./astractl.sh status database", "G19": " ¨ 정상 ¨ 장애:", "H19": " ¨ 정상 ¨ 장애:",
             "F21": "./vipctl.sh has", "G21": " ¨ Active [  ]", "H21": " ¨ Active [  ]", "G22": " ¨ Standby",
             "H22": " ¨ Standby"}
    rich = {c: BOX.format("정상") for c in ("G15", "H15", "G19", "H19")}
    rich.update({"G21": ACTIVE, "H21": ACTIVE, "G22": STANDBY, "H22": STANDBY})
    return cells, rich


def test_collect_pairs_by_host():
    ins = cti.collect_inputs([MPRC, RES.replace("cti@astra01", "astra@kvm-astra-01")])
    assert len(ins) == 1 and ins[0].role == "master" and ins[0].address == "192.0.2.138" and ins[0].resource_text


def test_plan_master_values_slave_checks():
    cells, rich = _cells()
    ins = cti.collect_inputs([MPRC + "\n" + RES])
    up, warns = cti.plan(cells, rich, ins, zero_ok="alink")
    assert up["G10"] == " IDLE  :  91.7 %, BUSY :  8.3 %" and "H10" not in up  # Slave 는 값 없음
    assert up["G11"] == " TOTAL :  3.6 G, USED :  1.5 G"
    assert up["G14"] == " /     :  9 % ( 33 / 388 G)"  # 디스크는 / 만, 맨 아래 칸
    assert "G12" not in up and "G13" not in up  # /data·/log 칸은 양식 그대로
    assert "þ" in up["G19"] and "þ" in up["H19"] and up["G19"].count("þ") == 1  # 정상만 체크
    assert "G15" not in up and any("alink" in w and "쓰지 않는" in w for w in warns)
    assert "192.0.2.138" in up["G21"] and "þ" in up["G21"] and "H21" not in up
    assert "þ" in up["H22"] and "G22" not in up


def test_process_down_left_blank_with_warning():
    cells, rich = _cells()
    up, warns = cti.plan(cells, rich, cti.collect_inputs([MPRC]))
    assert "G15" not in up and any("alink 미기동" in w for w in warns)
    assert any("top/free/df 출력이 없어" in w for w in warns)


def test_cli_writes_cti_sheet(tmp_path):
    wb = openpyxl.Workbook()
    wb.active.title = "점검내역"
    wb.active["F30"] = "#display alarms"
    ws = wb.create_sheet("CTI_v1")
    for c, v in _cells()[0].items():
        ws[c] = v
    for r in (10, 11, 12, 15, 19, 21):
        ws[f"C{r}"] = "A"  # 항목 행 표시 (입력 칸 목록은 이 행만)
    tpl = tmp_path / "t.xlsx"
    wb.save(tpl)
    f = tmp_path / "cti.txt"
    f.write_text(MPRC + "\n" + RES, encoding="utf-8")
    out = tmp_path / "o.xlsx"
    assert main(["--template", str(tpl), "-o", str(out), "--astra-zero-ok", "ham,dbproxy,alink,stats,qator", str(f)]) == 0
    got = openpyxl.load_workbook(out)["CTI_v1"]
    assert got["G10"].value.strip().startswith("IDLE  :  91.7 %")
    # 서식 없는 칸(테스트 양식)의 체크박스는 못 찾음 → 경고만, 칸은 그대로
    assert got["G19"].value == " ¨ 정상 ¨ 장애:"
