"""CM 의 list media-gateway 로 G450 찾기 (가상 CM·G450, 화면 형식은 실출력과 같고 값은 가상)."""

import pytest

from pbx_ops.collect import gateways, runs
from pbx_ops.collect.config import ConfigError, parse_config
from pbx_ops.collect.runner import collect, plan
from pbx_ops.collect.sites import SiteForm, render_ini, validate
from pbx_ops.collect.transport import CollectError, FakeTransport
from pbx_ops.gui.model import build_view
from sunt_fake import CLEAR_BODY, ESC, PROMPT, FakeSunt, FakeSuntChannel
from test_collect_devices import G450, WHEN, FakeShell

HEAD = """Num Name                 Serial No/     IPV4 Address/     Type    NetRgn   Reg?
                        FW Ver/HW Vint/ IPV6 Address/
                        RecRule         Cntrl IP Addr
"""


def _row(num, name, ip, kind="g450", reg="y"):
    return (f"\n{num:<4}{name:<21}{'00N000000000':<15}{ip:<18}{kind:<10}{'2':<8}{reg}\n"
            f"{'':24}43 .9  .0  /3\n{'':24}{'none':<16}192.0.2.10\n")


LIST = (HEAD + _row(1, "GW 1", "192.0.2.20") + _row(2, "GW-2", "192.0.2.21") + _row(3, "BRANCH", "", reg="n")
        + _row(4, "OLD", "192.0.2.23", "g250"))
CONFIG = """
[site]
name = lab
host = 192.0.2.10
username = u
timeout = 1
[sat]
commands =
    list station
[gateways]
username = gw
"""


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr("pbx_ops.collect.shell.SETTLE", 0.01)


class FakeCm(FakeSunt):
    listing = LIST

    def feed(self, data):
        if data != gateways.COMMAND + "\r" or self.listing is None:
            return super().feed(data)
        self.sent.append(data)
        body = "".join(f"{ESC}[{r};1H{ln}" for r, ln in enumerate(self.listing.splitlines(), 3))
        return (CLEAR_BODY + body + f"{ESC}7{ESC}[23;0H{ESC}[0;7mCommand successfully completed{ESC}[0m{ESC}8" + PROMPT)


def _run(tmp_path, config=CONFIG, listing=LIST):
    cm, seen = FakeCm(), []
    cm.listing = listing

    def connect(d):
        seen.append(d)
        return FakeTransport(FakeShell("X(super)# ", G450))

    return collect(parse_config(config), FakeTransport(FakeSuntChannel(cm)), tmp_path, now=WHEN,
                   log=lambda m: None, connect=connect), seen, cm


def test_parse_columns():
    got = gateways.parse(HEAD + _row(12, "NAME WITH 20 CHARS  ", "192.0.2.20") + HEAD + _row(13, "", "192.0.2.21"))
    assert [(g.num, g.name, g.address, g.type, g.registered) for g in got.gateways] == [
        ("12", "NAME WITH 20 CHARS", "192.0.2.20", "g450", True), ("13", "", "192.0.2.21", "g450", True)]
    assert gateways.parse(HEAD + "\n5   BROKEN LINE\n").unparsed == ["5   BROKEN LINE"]


def test_found_gateways_are_collected(tmp_path):
    res, seen, cm = _run(tmp_path)
    assert gateways.COMMAND + "\r" in cm.sent  # SAT 명령 목록에 없어도 실행
    assert [(d.name, d.host, d.username, d.port) for d in seen] == [("mg1-GW-1", "192.0.2.20", "gw", 22),
                                                                   ("mg2-GW-2", "192.0.2.21", "gw", 22)]
    errors = {r.device: r.error for r in res.failed}
    assert set(errors) == {"G450 mg3-BRANCH", "G250 mg4-OLD"} and "등록되지 않은" in errors["G450 mg3-BRANCH"]
    run = runs.load(res.out_dir)
    rows = {i.item: i for i in build_view(run.files, now=WHEN, failures=run.failures).items}
    assert "고장 없음" in rows["G450 장비 (mg1-GW-1)"].detail and "G450 장비 (mg2-GW-2)" in rows
    assert rows["게이트웨이 등록"].status == "확인필요" and "BRANCH" in rows["게이트웨이 등록"].detail


def test_manually_registered_gateway_is_not_collected_twice(tmp_path):
    _, seen, _ = _run(tmp_path, CONFIG + "[device own]\ntype = g450\nhost = 192.0.2.20\nusername = x\n")
    assert [d.name for d in seen] == ["mg2-GW-2", "own"]


def test_list_failure_is_reported(tmp_path):
    res, seen, _ = _run(tmp_path, listing=None)
    assert not seen and any(r.device == "G450 자동 찾기" for r in res.failed)


def test_gateways_share_one_password():
    from pbx_ops.collect.devices import resolve_passwords

    cfg = parse_config(CONFIG)
    d = gateways.to_device(gateways.parse(LIST).gateways[0], "gw")
    assert resolve_passwords("u", "cm", cfg.logins, {"gateways": "g"})[0][d.login] == "g"
    assert [m.name for m in resolve_passwords("u", "cm", cfg.logins, {})[1]] == ["gateways"]


def test_config_and_plan():
    cfg = parse_config(CONFIG)
    back = parse_config(render_ini(SiteForm.from_config(cfg)))
    assert (back.gateway_user, back.gateway_port, back.sat_plan) == ("gw", 22, ["list station", gateways.COMMAND])
    assert ("sat", gateways.COMMAND) in plan(cfg) and any("show faults" == c for _, c in plan(cfg))
    off = parse_config(CONFIG[:CONFIG.index("[gateways]")])
    assert ("sat", gateways.COMMAND) not in plan(off) and off.logins == []
    with pytest.raises(ConfigError, match="장비 이름으로"):
        parse_config(CONFIG + "[device gateways]\ntype = g450\nhost = h\nusername = u\n")
    with pytest.raises(ConfigError, match="G450 계정"):
        validate(SiteForm(name="a", host="h", username="u", gateway_user="a b"))


def test_one_gateway_failure_does_not_stop_the_next(tmp_path):
    tried = []

    def connect(d):
        tried.append(d.name)
        raise CollectError("로그인 실패")

    collect(parse_config(CONFIG), FakeTransport(FakeSuntChannel(FakeCm())), tmp_path, now=WHEN, log=lambda m: None,
            connect=connect)
    assert tried == ["mg1-GW-1", "mg2-GW-2"]


def test_real_sample():
    from pathlib import Path

    p = Path(__file__).resolve().parents[1] / "samples/cm_sat/real/list_media_gateway.txt"
    got = gateways.parse(p.read_text(encoding="utf-8"))
    assert [(g.num, g.name, g.address, g.type, g.registered) for g in got.gateways] == [
        ("1", "GW-001", "192.0.2.205", "g450", True)]
    assert build_view([str(p)], now=WHEN).items[0].status == "OK"
