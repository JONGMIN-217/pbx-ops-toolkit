"""녹취(VTM) 점검서 시트 — top/free/df 는 CTI 와 같은 칸 형식, last/ps/ss 는 확인 사항 요약만 (가상 샘플)."""

from datetime import datetime
from pathlib import Path

import pytest

from pbx_ops.linux import checks
from pbx_ops.linux import resources as res
from pbx_ops.report_fill import vtm
from pbx_ops.report_fill.cli import main

ROOT = Path(__file__).resolve().parent.parent
VTM = (ROOT / "samples/linux/virtual/vtm_check.txt").read_text(encoding="utf-8")
CTI_RES = (ROOT / "samples/linux/real/astra_top_free_df.txt").read_text(encoding="utf-8")


def _cells():
    return {"G9": "Master",
            "F10": "top -n 1", "G10": " IDLE  :      %, BUSY :      %",
            "F11": "free -h", "G11": " TOTAL :      G, USED :      G",
            "F12": "df -h ", "G12": " /data :      % (   /   G)", "G13": " /log  :      % (   /   G)",
            "G14": "       :      % (   /   G)",
            "F15": "last -F reboot | head -5", "F16": "ps -ef | grep -i sql", "F17": "ss -nlpt",
            "G18": "Master", "F20": "Webpage - 녹음 청취"}


def test_parsers():
    _, cmds = res.split_commands(VTM, keep=None)
    boots = checks.parse_last_reboot(cmds["last"])
    assert boots[0] == {"start": datetime(2026, 11, 3, 3, 12, 45), "running": True} and len(boots) == 2
    procs = checks.parse_ps_grep(cmds["ps"])
    assert [p["name"] for p in procs] == ["mysqld"]  # grep 자신은 뺌
    ports = checks.parse_ss_listen(cmds["ss"])
    assert [(p["port"], p["process"]) for p in ports] == [(22, "sshd"), (3306, "mysqld"), (8080, "java")]


def test_looks_like_only_vtm():
    assert vtm.looks_like(VTM) and not vtm.looks_like(CTI_RES)
    assert vtm.is_sheet("녹취 점검서") and not vtm.is_sheet("CTI_v1")


def test_plan_fills_resources_and_summarizes_rest():
    up, warns = vtm.plan(_cells(), [VTM])
    assert up["G10"] == " IDLE  :  93.8 %, BUSY :  6.2 %"
    assert up["G11"] == " TOTAL :  31 G, USED :  6.9 G"
    assert up["G14"] == " /     :  21 % ( 21 / 100 G)" and "G12" not in up and "G13" not in up
    assert not {"G15", "G16", "G17"} & set(up)
    joined = "\n".join(warns)
    assert "최근 재기동 2026-11-03 03:12" in joined and "mysqld" in joined and "3306(mysqld)" in joined


def test_cli_fills_vtm_sheet_not_cti(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    wb.active.title = "점검내역"
    wb.active["F30"] = "#display alarms"
    cti_ws = wb.create_sheet("CTI_v1")
    cti_ws["G9"], cti_ws["F10"], cti_ws["G10"] = "Master", "top -n 1", " IDLE  :      %, BUSY :      %"
    ws = wb.create_sheet("녹취 점검서")
    for c, v in _cells().items():
        ws[c] = v
    for r in (10, 11, 12, 15, 16, 17):
        ws[f"C{r}"] = "A"
    cti_ws["C10"] = "A"
    tpl = tmp_path / "t.xlsx"
    wb.save(tpl)
    f = tmp_path / "vtm.txt"
    f.write_text(VTM, encoding="utf-8")
    out = tmp_path / "o.xlsx"
    assert main(["--template", str(tpl), "-o", str(out), str(f)]) == 0
    got = openpyxl.load_workbook(out)
    assert got["녹취 점검서"]["G10"].value.strip() == "IDLE  :  93.8 %, BUSY :  6.2 %"
    assert got["CTI_v1"]["G10"].value == " IDLE  :      %, BUSY :      %"  # CTI 시트는 그대로


def test_gui_summary_includes_vtm_info():
    s = res.item_summary(VTM)
    assert s.item == "서버 자원 (vtm01)" and "최근 재기동 2026-11-03" in s.detail and "3306(mysqld)" in s.detail
