"""Astra CTI astramprc.sh 요약 (사내 테스트 서버 실출력 마스킹본)."""

from pathlib import Path

from pbx_ops.astra import mprc
from pbx_ops.collect import sites
from pbx_ops.collect.config import parse_config
from pbx_ops.gui.model import build_view

REAL = Path(__file__).resolve().parent.parent / "samples" / "astra" / "real" / "astramprc.txt"
TEXT = REAL.read_text(encoding="utf-8")
UNUSED = "ham, dbproxy, alink, stats, qator"  # 사내 테스트 서버에서 쓰지 않는 기능


def test_parse_real():
    d = mprc.parse(TEXT)
    assert (d["system"], d["server"], d["address"], d["time"]) == ("ASTRA", "master", "192.0.2.138", "2026-12-16 09:23:40")
    assert [p["name"] for p in d["processes"]] == ["ham", "database", "dbproxy", "alink", "stats", "qator", "webadmin"]
    assert d["processes"][1] == {"name": "database", "pid": 710, "start": "2026-12-07 07:56:41"}
    assert mprc.looks_like(TEXT) and not mprc.looks_like("list station\n")


def test_zero_without_site_list_needs_check():
    it = mprc.item_summary(TEXT)
    assert (it.item, it.status, it.issues) == ("Astra CTI (master)", "확인필요", 5)
    assert "미기동(0) 5: ham, dbproxy, alink, stats, qator" in it.detail and "사이트 설정" in it.detail


def test_zero_ok_list_makes_ok():
    it = mprc.item_summary(TEXT, UNUSED)
    assert it.status == "OK"
    assert it.detail == "실행 2/7 (database, webadmin), 사용 안 함(사이트 설정) 5"
    part = mprc.item_summary(TEXT, "ham dbproxy")  # 공백 구분도 받음
    assert part.status == "확인필요" and part.issues == 3 and "alink, stats, qator" in part.detail


def test_site_config_roundtrip(tmp_path):
    f = sites.SiteForm(name="site-a", host="192.0.2.10", username="inspector", astra_zero_ok="ham, DBproxy")
    sites.save(f, tmp_path)
    cfg = sites.load("site-a", tmp_path)
    assert cfg.astra_zero_ok == ["dbproxy", "ham"]
    assert sites.SiteForm.from_config(cfg).astra_zero_ok == "dbproxy, ham"
    plain = parse_config("[site]\nname = b\nhost = 192.0.2.1\nusername = u\n[shell]\ncommands =\n    df -h\n")
    assert plain.astra_zero_ok == []


def test_gui_view_astra_row(tmp_path):
    p = tmp_path / "astra.txt"
    p.write_text(TEXT, encoding="utf-8")
    assert build_view([str(p)]).rows()[0][3] == "확인필요"
    assert build_view([str(p)], astra_zero_ok=UNUSED).rows() == [
        ("Astra CTI", "Astra CTI (master)", "astramprc.sh", "OK", "실행 2/7 (database, webadmin), 사용 안 함(사이트 설정) 5")]
