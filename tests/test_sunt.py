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


# ---------- 실샘플 재생 (사내 CM, SSH 5022, sunt, 마스킹본)

def _replay_segments():
    import re
    from pathlib import Path

    raw = (Path(__file__).parent.parent / "samples" / "collect" / "real" / "list_station_sunt.log"
           ).read_bytes().decode("latin-1")
    i0 = raw.index("[513] ") + 6
    p1 = re.search(r"\x1b\[24;1H\x1b\[KCommand: ", raw).end()
    segs, pos = [raw[:i0], raw[i0:p1]], p1
    for m in re.finditer(r"NEXT PAGE to continue.*?Prv Pg \x1b\[0m\x1b8", raw, re.S):
        segs.append(raw[pos:m.end()])
        pos = m.end()
    segs.append(raw[pos:raw.index("Command: e\x08")])  # 마지막 페이지 + 프롬프트까지
    return segs


class _Replay(FakeSuntChannel):
    """실제 로그를 보낸 순서대로 돌려주는 채널 (응답 1개 = 보낸 입력 1개)."""

    def __init__(self):
        from pbx_ops.collect.transport import Channel

        Channel.__init__(self)
        self.segs = _replay_segments()
        self._pending = self.segs.pop(0)
        self.sent = []

    def _send(self, data):
        self.sent.append(data)
        if self.segs:
            self._pending += self.segs.pop(0)


def test_real_log_replay_matches_screen_capture_sample():
    from pathlib import Path

    s = SuntSession(_Replay(), timeout=2, settle=0.01)
    s.login()
    res = s.run("list station")
    assert len(res.pages) == 4 and res.ok
    assert s.ch.sent == ["sunt\r", "list station\r"] + ["\x1b[18~"] * 3
    got = analyze_text(res.screen_text()).parsed["list station"].records
    sample = Path(__file__).parent.parent / "samples" / "cm_sat" / "real" / "list_station.txt"
    want = analyze_text(sample.read_text(encoding="utf-8")).parsed["list station"].records
    assert len(got) == 25
    assert [(r["ext"], r["port"], r["name"], r["type"]) for r in got] == \
           [(r["ext"], r["port"], r["name"], r["type"]) for r in want]
