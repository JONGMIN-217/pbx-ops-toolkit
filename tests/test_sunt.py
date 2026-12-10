from datetime import datetime

import pytest

from pbx_ops.collect import safety
from pbx_ops.collect.config import parse_config
from pbx_ops.collect.runner import collect
from pbx_ops.collect.screen import Screen
from pbx_ops.collect.sunt import SuntSession
from pbx_ops.collect.transport import CollectError, FakeTransport
from pbx_ops.cm_sat.analyzer import analyze_text
from sunt_fake import FakeSunt, FakeSuntChannel

ESC = "\x1b"


def session(fake=None, **kw):
    s = SuntSession(FakeSuntChannel(fake), timeout=2, settle=0.01, **kw)
    s.login()
    return s


# ---------- 화면 해석기

def test_screen_cursor_and_clear():
    s = Screen()
    s.feed(f"{ESC}[3;5Hhello{ESC}[3;1Habc{ESC}[24;0H{ESC}[KCommand: x")
    assert s.line(3) == "abc hello"
    assert s.line(24) == "Command: x"
    s.feed(f"{ESC}[3;3H{ESC}[K")
    assert s.line(3) == "ab"
    s.feed(f"{ESC}[2J")
    assert s.text().strip() == ""


def test_screen_save_restore_tab_and_reset():
    s = Screen()
    s.feed(f"{ESC}[5;1Hab{ESC}7{ESC}[1;1Htop{ESC}8cd\t|")
    assert s.line(5) == "abcd    |" and s.line(1) == "top"
    s.feed(f"{ESC}[21;3|{ESC}SB{ESC}[?99h{ESC}[0;7m")  # 무시되는 시퀀스
    s.feed(f"{ESC}c")
    assert s.text().strip() == ""


# ---------- 세션

def test_login_and_multi_page():
    s = session()
    res = s.run("list station")
    assert len(res.pages) == 2 and res.ok
    assert res.message == "Command successfully completed"
    assert "Page   1" in res.pages[0] and "5010" in res.pages[1] and "5010" not in res.pages[0]
    assert s.ch.fake.sent[:2] == ["sunt\r", "list station\r"]
    assert s.ch.fake.sent.count(FakeSunt.NEXT) == 1


def test_pages_parse_like_screen_capture():
    res = session().run("list station")
    result = analyze_text(res.screen_text())
    exts = [r["ext"] for r in result.parsed["list station"].records]
    assert exts == ["5001", "5003", "5005", "5006", "5007", "5008", "5009", "5010"]
    rec = {r["ext"]: r for r in result.parsed["list station"].records}
    assert rec["5005"]["name"] == "User 01" and rec["5005"]["type"] == "9611"
    assert rec["5003"]["port"] == "X"


def test_single_page():
    res = session(FakeSunt(per_page=20)).run("list station")
    assert len(res.pages) == 1 and res.ok


def test_invalid_entry():
    res = session().run("list nothing-here")
    assert not res.ok and res.pages == []
    assert "invalid entry" in res.message


def test_page_limit_cancels():
    s = session(FakeSunt(per_page=2), max_pages=2)
    res = s.run("list station")
    assert len(res.pages) == 2 and not res.ok
    assert FakeSunt.CANCEL in s.ch.fake.sent


def test_refuses_change_command():
    with pytest.raises(safety.NotAllowed):
        session().run("change station 5001")


def test_logoff_confirms():
    s = session()
    s.logoff()
    assert s.ch.fake.sent[-2:] == ["logoff\r", "y\r"] and s.ch.fake.closed


def test_no_terminal_prompt_times_out():
    class Silent(FakeSunt):
        def greeting(self):
            return "Last login: ...\r\n$ "

    with pytest.raises(CollectError, match="터미널 타입"):
        SuntSession(FakeSuntChannel(Silent()), timeout=0.3, settle=0.01).login()


# ---------- 수집 전체

CONFIG = """
[site]
name = lab
host = 192.0.2.10
username = inspector
[sat]
commands =
    list station
    list nothing-here
"""


def test_collect_sunt_writes_screen_text(tmp_path):
    cfg = parse_config(CONFIG)
    assert cfg.terminal == "sunt" and cfg.next_page_key == "\x1b[18~"
    t = FakeTransport(FakeSuntChannel())
    res = collect(cfg, t, tmp_path, now=datetime(2026, 12, 10, 11, 0), log=lambda m: None)
    out = tmp_path / "lab" / "20261210_1100"
    text = (out / "list_station.txt").read_text(encoding="utf-8")
    assert "STATIONS" in text and "User 06" in text
    assert (out / "list_station.sunt.log").exists()
    assert [r.command for r in res.failed] == ["list nothing-here"]
    assert "invalid entry" in res.failed[0].error


def test_config_key_and_terminal():
    cfg = parse_config(CONFIG.replace("[sat]", "[sat]\nterminal = SUNT\nnext_page_key = esc[230z"))
    assert cfg.terminal == "sunt" and cfg.next_page_key == "\x1b[230z"
    from pbx_ops.collect.config import ConfigError

    with pytest.raises(ConfigError, match="terminal"):
        parse_config(CONFIG.replace("[sat]", "[sat]\nterminal = vt220"))
