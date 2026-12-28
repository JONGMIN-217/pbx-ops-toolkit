"""SAT 접속 때 PIN 질문 (가상 sunt 장비)."""

import json

import pytest

from pbx_ops.collect.config import parse_config
from pbx_ops.collect.runner import collect
from pbx_ops.collect.sunt import SuntSession
from pbx_ops.collect.transport import CollectError, FakeTransport, ScriptedChannel
from sunt_fake import FakeSunt, FakeSuntChannel

PIN = "739154"
CONFIG = "[site]\nname = lab\nhost = 192.0.2.10\nusername = u\n[sat]\ncommands =\n    list station\n"


def _session(fake, pin=""):
    return SuntSession(FakeSuntChannel(fake), timeout=1, settle=0.01, pin=pin)


def test_pin_is_sent_when_asked():
    fake = FakeSunt(pin=PIN)
    s = _session(fake, PIN)
    s.login()
    assert fake.sent == [PIN + "\r", "sunt\r"]
    assert s.run("list station").ok


def test_pin_is_not_sent_when_not_asked():
    fake = FakeSunt()
    _session(fake, PIN).login()
    assert fake.sent == ["sunt\r"]


def test_missing_pin_says_so():
    fake = FakeSunt(pin=PIN)
    with pytest.raises(CollectError, match="PIN 칸"):
        _session(fake).login()
    assert fake.sent == []


def test_wrong_pin_is_sent_once():
    fake = FakeSunt(pin=PIN)
    with pytest.raises(CollectError, match="맞지 않습니다"):
        _session(fake, "000000").login()
    assert fake.sent == ["000000\r"]


def test_pin_echo_is_hidden_in_error():
    ch = ScriptedChannel("Pin: ", {"*": f"{PIN}\r\nplease wait"})
    with pytest.raises(CollectError) as e:
        SuntSession(ch, timeout=0.2, settle=0.01, pin=PIN).login()
    assert PIN not in str(e.value) and "PIN 을 확인" in str(e.value)


def test_pin_is_not_saved(tmp_path):
    logs = []
    res = collect(parse_config(CONFIG), FakeTransport(FakeSuntChannel(FakeSunt(pin=PIN))), tmp_path,
                  log=logs.append, pin=PIN)
    assert not res.failed
    saved = "".join(p.read_text(encoding="utf-8", errors="replace") for p in res.out_dir.iterdir())
    assert "list station" in saved and PIN not in saved and PIN not in "".join(logs)
    assert json.loads((res.out_dir / "manifest.json").read_text(encoding="utf-8"))["commands"][0]["ok"]
