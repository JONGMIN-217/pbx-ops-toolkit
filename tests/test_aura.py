"""AES / SM swversion·statapp 요약 (실출력 마스킹본, 2026-12-16)."""

from pathlib import Path

from pbx_ops.aura import status
from pbx_ops.gui.model import build_view

REAL = Path(__file__).resolve().parent.parent / "samples" / "aura" / "real"
AES = (REAL / "aes_swversion_statapp.txt").read_text(encoding="utf-8")
SM = (REAL / "sm_swversion_statapp.txt").read_text(encoding="utf-8")


def test_split_and_detect():
    host, cmds = status.split_commands(AES)
    assert host == "aes01" and list(cmds) == ["swversion", "statapp"]
    assert status.product(AES, cmds) == "AES"
    host, cmds = status.split_commands(SM)
    assert host == "sm01" and status.product(SM, cmds) == "SM"
    assert not status.looks_like("list station\n")


def test_aes_real_ok():
    it = status.item_summary(AES)
    assert (it.item, it.command, it.status) == ("AES (aes01)", "swversion/statapp", "OK")
    assert it.detail == "AES 10.2.1.4.0.34-0, 서비스 13/13 실행, WebLM reachable"


def test_sm_real_ok():
    it = status.item_summary(SM)
    assert (it.item, it.status) == ("SM (sm01)", "OK")
    assert it.detail == "SM 10.2.0.0.1020019, 프로세스 9/9 UP"


def test_aes_service_down_and_weblm():
    t = AES.replace("TOMCAT : active (running)", "TOMCAT : inactive (dead)").replace(
        "PRIMARY WEBLM: reachable", "PRIMARY WEBLM: unreachable")
    it = status.item_summary(t)
    assert it.status == "확인필요" and it.issues == 2
    assert "서비스 12/13 실행" in it.detail and "TOMCAT inactive (dead)" in it.detail
    assert "PRIMARY WEBLM unreachable" in it.detail


def test_sm_process_partial():
    t = SM.replace("mgmt            177/177 UP", "mgmt            170/177 UP").replace(
        "cassandra        82/ 82 UP", "cassandra         0/ 82 DOWN")
    it = status.item_summary(t)
    assert it.status == "확인필요" and it.issues == 2
    assert "프로세스 7/9 UP" in it.detail and "mgmt 170/177 UP" in it.detail and "cassandra 0/82 DOWN" in it.detail


def test_statapp_only_without_prompt(tmp_path):
    only = SM[SM.index("Watchdog"):].replace("[admin@sm01 ~]$", "")
    it = status.item_summary(only)
    assert (it.item, it.command, it.status) == ("SM", "statapp", "OK")
    p = tmp_path / "sm.txt"
    p.write_text(SM, encoding="utf-8")
    q = tmp_path / "aes.txt"
    q.write_text(AES, encoding="utf-8")
    rows = build_view([str(p), str(q)]).rows()
    assert [r[:2] for r in rows] == [("AES", "AES (aes01)"), ("SM", "SM (sm01)")]
