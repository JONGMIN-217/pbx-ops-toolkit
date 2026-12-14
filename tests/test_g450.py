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
    assert (it.item, it.command, it.status) == ("G450 장비 (G450-001)", "show system", "OK")
    assert it.detail == "G450 FW 43.9.0, 가동 7일, PSU 2개, MP80, FAN 정상"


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
    assert v.rows() == [("G450 장비 (G450-001)", "show system", "OK", "G450 FW 43.9.0, 가동 7일, PSU 2개, MP80, FAN 정상")]
