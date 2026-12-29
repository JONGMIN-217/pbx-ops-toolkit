"""G450 show system 요약 (사내 G450 실출력 마스킹본)."""

from pathlib import Path

from pbx_ops.g450 import show
from pbx_ops.gui.model import build_view

REAL = Path(__file__).resolve().parent.parent / "samples" / "g450" / "real" / "show_system.txt"
TEXT = REAL.read_text(encoding="utf-8")


def test_parse_real():
    d = show.parse_show_system(TEXT)
    assert d["host"] == "G450-001"
    assert d["Uptime (d,h:m:s)"] == "7,01:16:19"  # 키 안의 ':' 처리
    assert d["Mainboard FW Vintage"] == "43.9.0" and d["PSU #2"] == "AC 400W"
    assert d["System Name"] == "" and d["Media Socket #4"] == "Not present"
    assert show.looks_like_show_system(TEXT)
    assert not show.looks_like_show_system("list station\n")


def test_item_summary_real():
    it = show.item_summary(TEXT)
    assert (it.item, it.command, it.status) == ("G450 장비 (G450-001)", "show system", "확인필요")  # 나머지 명령이 없으면 정상으로 보지 않음
    assert it.detail == "G450 FW 43.9.0, 가동 7일, PSU 2개, MP80, FAN 정상 — show mgc, show faults 결과 없음"


def test_fan_missing_and_recent_reboot():
    t = TEXT.replace("FAN Tray                : Present", "FAN Tray                : Not present")
    t = t.replace("7,01:16:19", "0,03:10:00").replace("PSU #2                  : AC 400W",
                                                        "PSU #2                  : Not present")
    it = show.item_summary(t)
    assert it.status == "확인필요" and "FAN Tray Not present" in it.detail
    assert "최근 재기동" in it.detail and "PSU 1개" in it.detail


def test_psu_fault():
    it = show.item_summary(TEXT.replace("PSU #1                  : AC 400W", "PSU #1                  : AC 400W (Fault)"))
    assert it.status == "확인필요" and "PSU #1" in it.detail


def test_gui_view_g450_row(tmp_path):
    p = tmp_path / "g450.log"
    p.write_text(TEXT, encoding="utf-8")
    v = build_view([str(p)])
    assert v.rows() == [("G450", "G450 장비 (G450-001)", "show system", "확인필요",
                         "G450 FW 43.9.0, 가동 7일, PSU 2개, MP80, FAN 정상 — show mgc, show faults 결과 없음")]


FULL = (REAL.parent / "show_system_mgc_faults.txt").read_text(encoding="utf-8")


def test_split_commands_real():
    cmds = show.split_commands(FULL)
    assert list(cmds) == ["show system", "show mgc", "show faults"]
    assert "SW Version" not in cmds["show system"]  # mgc 의 '키 : 값' 이 섞이지 않음
    assert show.host_name(FULL) == "G450-002"


def test_parse_mgc_and_faults_real():
    cmds = show.split_commands(FULL)
    mgc = show.parse_mgc(cmds["show mgc"])
    assert (mgc["registered"], mgc["link"], mgc["encryption"]) == ("YES", "UP", "PTLS")
    assert mgc["primary"] == ["192.0.2.30"] and mgc["secondary"] == [] and mgc["sls"] == "disabled"
    assert show.parse_faults(cmds["show faults"]) == {"faults": [], "indications": [], "led": "off", "read": True}


def test_item_summary_full_real():
    it = show.item_summary(FULL)
    assert (it.item, it.command, it.status) == ("G450 장비 (G450-002)", "show system/mgc/faults", "OK")
    assert it.detail == ("G450 FW 43.30.0, 가동 6일, PSU 1개, MP160×2, FAN 정상, "
                         "MGC 등록 (H.248 UP, PTLS), 보조 MGC 없음 (참고), 고장 없음")


def test_mgc_down_and_active_fault():
    t = FULL.replace("Registered  : YES", "Registered  : NO").replace("H248 Link Status    : UP",
                                                                      "H248 Link Status    : DOWN")
    t = t.replace("No Fault Messages", "  1  Media Module 2 failed  (cd 13)")
    t = t.replace("ALM LED is off", "ALM LED is on")
    it = show.item_summary(t)
    assert it.status == "확인필요" and it.issues == 4
    assert "MGC 미등록(Registered NO)" in it.detail and "H.248 링크 DOWN" in it.detail
    assert "활성 고장 1건" in it.detail and "ALM LED 켜짐" in it.detail


def test_faults_only_without_prompt(tmp_path):
    only = FULL[FULL.index("CURRENTLY ACTIVE FAULTS"):]
    assert show.looks_like_g450(only)
    p = tmp_path / "faults.txt"
    p.write_text(only, encoding="utf-8")
    rows = build_view([str(p)]).rows()
    assert rows == [("G450", "G450 장비", "show faults", "확인필요", "고장 없음 — show system, show mgc 결과 없음")]


def test_fault_group_title_is_not_a_fault():
    """실장비 화면(2026-12-28)처럼 묶음 제목이 있는 show faults."""
    t = FULL.replace("No Fault Messages", "-- Hardware Faults --\n + Multiple fans outage, 12/27-19:46:47.00\n"
                                          " + MGP power warning, 12/27-19:46:47.00")
    it = show.item_summary(t)
    assert "활성 고장 2건: + Multiple fans outage" in it.detail and "Hardware Faults" not in it.detail
    assert it.status == "확인필요" and "FAN 정상" not in it.detail
