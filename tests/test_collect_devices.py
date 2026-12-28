"""CM 외 장비 수집: 실샘플 출력을 돌려주는 가상 장비로 접속 → 저장 → 정기점검 표까지."""

import json
import re
import threading
from datetime import datetime
from pathlib import Path

import pytest

from pbx_ops.collect import pipeline, runs
from pbx_ops.collect.config import ConfigError, parse_config
from pbx_ops.collect.devices import ALLOWED, Device
from pbx_ops.collect.runner import collect
from pbx_ops.collect.shell import ShellSession
from pbx_ops.collect.sites import SiteForm, render_ini, validate
from pbx_ops.collect.transport import Channel, CollectError, FakeTransport, Stopped
from pbx_ops.gui.model import build_view
from pbx_ops.report_fill.planner import split_texts
from sunt_fake import FakeSuntChannel

ROOT = Path(__file__).resolve().parents[1] / "samples"
WHEN = datetime(2026, 12, 28, 9, 40)
CONFIG = """
[site]
name = lab
host = 192.0.2.10
username = u
timeout = 1
[sat]
commands =
    list station
[device gw1]
type = g450
host = 192.0.2.20
username = u
[device aes1]
type = aes
host = 192.0.2.30
username = u
[device sm1]
type = sm
host = 192.0.2.40
username = u
[device cti1]
type = astra
host = 192.0.2.50
username = u
[astra]
zero_ok = ham, dbproxy, alink, stats, qator
"""


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr("pbx_ops.collect.shell.SETTLE", 0.01)


def _outputs(path: str) -> dict:
    """실샘플에서 명령별 결과만 뽑는다."""
    out, cmd = {}, None
    for line in (ROOT / path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(?:\[\S+ ~\]\$|\S+\(super\)#)\s*(.*)$", line)
        if m:
            cmd = m.group(1).strip()
        elif cmd:
            out.setdefault(cmd, []).append(line)
    return {k: "\r\n".join(v) for k, v in out.items()}


G450 = _outputs("g450/real/show_system_mgc_faults.txt")
AES = _outputs("aura/real/aes_swversion_statapp.txt")
SM = _outputs("aura/real/sm_swversion_statapp.txt")
_RES = _outputs("linux/real/astra_top_free_df.txt")
CTI = {**_outputs("astra/real/astramprc.txt"), "top -b -n 1": next(v for k, v in _RES.items() if k.startswith("top")),
       "free -h": _RES["free -h"], "df -h": _RES["df -h"]}


class FakeShell(Channel):
    """명령을 되비추고 결과와 프롬프트를 보내는 장비. page 를 정하면 그 줄마다 안내 문구에서 멈춘다."""

    def __init__(self, prompt, replies, page=0, greeting="Last login: x from 192.0.2.1\r\n", dead_after=None):
        super().__init__()
        self.prompt, self.replies, self.page, self.dead_after = prompt, replies, page, dead_after
        self.sent, self.rest = [], []
        self._pending = greeting + prompt

    def _send(self, data):
        self.sent.append(data)
        if data == " ":
            self._pending += "\r" + " " * 50 + "\r" + self._next()
            return
        cmd = data.strip()
        if self.dead_after is not None and len(self.sent) > self.dead_after:
            return
        body = self.replies.get(cmd, f"-bash: {cmd.split()[0]}: command not found")
        self.rest = body.split("\r\n")
        self._pending += data + "\n" + self._next()

    def _next(self):
        n = self.page or len(self.rest)
        now, self.rest = self.rest[:n], self.rest[n:]
        text = "\r\n".join(now) + "\r\n"
        return text + ("--type q to quit or space key to continue--" if self.rest else self.prompt)

    def _recv(self, wait):
        out, self._pending = self._pending, ""
        return out


CHANNELS = {
    "gw1": lambda: FakeShell("GW-X(super)# ", G450, page=22),
    "aes1": lambda: FakeShell("\x1b]0;admin@h: ~\x07\x1b[?2004h[admin@same ~]$ ", AES),
    "sm1": lambda: FakeShell("[admin@same ~]$ ", SM),
    "cti1": lambda: FakeShell("cti> ", CTI),
}


def _run(tmp_path, config=CONFIG, channels=CHANNELS):
    used = {}

    def connect(d):
        used[d.name] = ch = channels[d.name]()
        return FakeTransport(ch)

    res = collect(parse_config(config), FakeTransport(FakeSuntChannel()), tmp_path, now=WHEN,
                  log=lambda m: None, connect=connect)
    return res, used


def test_all_devices_reach_inspection_table(tmp_path):
    res, used = _run(tmp_path)
    assert not res.failed, res.failure_lines()
    assert " " in used["gw1"].sent  # 페이지 넘김
    run = runs.load(res.out_dir)
    view = build_view(run.files, now=WHEN, astra_zero_ok="ham, dbproxy, alink, stats, qator", failures=run.failures)
    rows = {it.item: it for it in view.items}
    for name in ("G450 장비 (gw1)", "AES (aes1)", "SM (sm1)", "Astra CTI (master)", "서버 자원 (cti1)"):
        assert rows[name].status == "OK", (name, rows)
    assert "서비스 13/13" in rows["AES (aes1)"].detail and "FW 43.30.0" in rows["G450 장비 (gw1)"].detail
    # 같은 호스트의 CTI 두 파일이 보고서 계획에서 CTI 로 묶인다
    texts = [(Path(f).name, Path(f).read_text(encoding="utf-8")) for f in run.files]
    _, g450, cti, vtm = split_texts(texts)
    assert len(g450) == 1 and len(cti) == 2 and not vtm


def test_recorder_server(tmp_path):
    """녹취 서버 (가상 샘플): 한 파일로 저장돼 보고서 계획에서 녹취로 분류된다."""
    v = _outputs("linux/virtual/vtm_check.txt")
    replies = {c: next(t for k, t in v.items() if k.split()[0] == c.split()[0])
               for c in ("top -b -n 1", "free -h", "df -h", "last -F reboot", "ps -ef | grep -i sql", "ss -nlpt")}
    config = CONFIG[:CONFIG.index("[device gw1]")] + "[device rec1]\ntype = vtm\nhost = 192.0.2.60\nusername = u\n"
    res, _ = _run(tmp_path, config, {"rec1": lambda: FakeShell("[root@rec ~]# ", replies)})
    assert not res.failed, res.failure_lines()
    text = (res.out_dir / "vtm_rec1.txt").read_text(encoding="utf-8")
    _, _, cti, vtm = split_texts([("vtm_rec1.txt", text)])
    assert vtm == [text] and not cti
    item = build_view([str(res.out_dir / "vtm_rec1.txt")], now=WHEN).items[0]
    assert "재기동" in item.detail and "LISTEN" in item.detail


def test_paged_output_equals_unpaged(tmp_path):
    a, _ = _run(tmp_path / "a")
    b, _ = _run(tmp_path / "b", channels={**CHANNELS, "gw1": lambda: FakeShell("GW-X(super)# ", G450)})
    assert (a.out_dir / "g450_gw1.txt").read_text() == (b.out_dir / "g450_gw1.txt").read_text()


def test_only_profile_commands_are_sent(tmp_path):
    _, used = _run(tmp_path)
    for ch in used.values():
        assert {s.strip() for s in ch.sent if s != " "} <= ALLOWED
    s = ShellSession(FakeShell("$ ", {}), timeout=1, settle=0.01)
    s.login()
    with pytest.raises(CollectError, match="허용 목록"):
        s.run("reboot")


def test_failures_do_not_stop_other_devices(tmp_path):
    def refuse():
        raise CollectError("로그인 실패")

    res, _ = _run(tmp_path, channels={
        **CHANNELS, "gw1": refuse,
        "aes1": lambda: FakeShell("[a@h ~]$ ", AES, dead_after=1),           # 두 번째 명령에서 멈춤
        "sm1": lambda: FakeShell("[a@h ~]$ ", AES)})                         # 종류를 잘못 고름
    lines = "\n".join(res.failure_lines())
    assert "실패 [G450 gw1] 명령 3개: 로그인 실패" in lines
    assert "[AES aes1] statapp" in lines and "장비 종류를 확인" in lines
    names = [Path(f).name for f in runs.load(res.out_dir).files]
    assert "aes_aes1.txt" in names and "sm_sm1.txt" not in names and "astra_cti1.txt" in names


def test_missing_command_is_reported(tmp_path):
    res, _ = _run(tmp_path, channels={**CHANNELS, "aes1": lambda: FakeShell("[a@h ~]$ ", {"statapp": AES["statapp"]})})
    assert [(r.command, r.ok) for r in res.results if r.device == "AES aes1"] == [("swversion", False), ("statapp", True)]


def test_banner_is_not_taken_for_prompt():
    ch = FakeShell("[a@h ~]$ ", AES, greeting="##########\r\n# notice #\r\n##########\r\n")
    s = ShellSession(ch, timeout=1, settle=0.01)
    s.login()
    assert s.prompt == "[a@h ~]$"


def test_stop_keeps_received_results(tmp_path):
    stop = threading.Event()

    class Slow(FakeShell):
        def _send(self, data):
            stop.set()  # 첫 명령을 보낸 뒤 중지, 장비는 답이 없음

    def make():
        ch = Slow("GW(super)# ", G450)
        ch.stopped = stop.is_set
        return ch

    res, used = _run(tmp_path, config=CONFIG.replace("timeout = 1", "timeout = 5"), channels={**CHANNELS, "gw1": make})
    assert res.stopped and list(used) == ["gw1"]
    m = json.loads((res.out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert m["stopped"] and m["commands"][0]["command"] == "list station" and m["commands"][0]["ok"]
    assert "192.0.2." not in json.dumps(m)
    assert runs.latest(tmp_path, "lab") is None


def test_sat_stop_between_pages_logs_off():
    from pbx_ops.collect.sunt import SuntSession
    from sunt_fake import FakeSunt

    fake = FakeSunt(per_page=2)
    ch = FakeSuntChannel(fake)
    s = SuntSession(ch, timeout=2, settle=0.01)
    s.login()
    ch.stopped = lambda: True
    with pytest.raises(Stopped):
        s.run("list station")
    s.logoff()
    assert fake.sent[-3:] == [FakeSunt.CANCEL, "logoff\r", "y\r"]


def test_pipeline_includes_devices(tmp_path):
    res, _ = _run(tmp_path)
    pipeline.run(res, analyze=True, astra_zero_ok=["ham", "dbproxy", "alink", "stats", "qator"])
    items = {i["item"]: i["status"] for i in json.loads((res.out_dir / "analysis.json").read_text(encoding="utf-8"))["items"]}
    assert items["AES (aes1)"] == "OK" and items["Astra CTI (master)"] == "OK"


def test_cm_disk_is_not_used_as_cti_server():
    df = _RES["df -h"].replace("\r", "")
    _, _, cti, _ = split_texts([("shell_df_h.txt", df)])
    assert cti == []


def test_collect_only_selected_and_keep_the_rest(tmp_path):
    """AES 만 실패한 뒤 AES 만 다시 수집하면 나머지는 앞 결과를 쓴다."""
    def go(when, aes, **kw):
        seen, states = [], []

        def connect(d):
            seen.append(d.name)
            if d.name == "aes1" and not aes:
                raise CollectError("로그인 실패")
            return FakeTransport(CHANNELS[d.name]())

        res = collect(parse_config(CONFIG), FakeTransport(FakeSuntChannel()), tmp_path, now=when, log=lambda m: None,
                      connect=connect, progress=lambda k, s: states.append((k, s)), **kw)
        return res, seen, states

    first, _, states = go(WHEN, False)
    assert states[-8:] == [("gw1", "수집 중"), ("gw1", "완료"), ("aes1", "수집 중"), ("aes1", "실패"),
                           ("sm1", "수집 중"), ("sm1", "완료"), ("cti1", "수집 중"), ("cti1", "완료")]
    second, seen, states = go(WHEN.replace(hour=10), True, only={"aes1"})
    assert seen == ["aes1"] and states == [("aes1", "수집 중"), ("aes1", "완료")] and second.counts() == (2, 0)
    a, b = runs.load(first.out_dir), runs.latest(tmp_path, "lab")
    assert b.folder == second.out_dir and {f[0] for f in a.failures} - {f[0] for f in b.failures} == {"AES aes1"}
    names = {Path(f).name for f in b.files}
    assert names == {Path(f).name for f in a.files} | {"aes_aes1.txt"}
    # 날짜가 다르면 섞지 않는다
    third, _, _ = go(WHEN.replace(day=29), True, only={"aes1"})
    assert {r.login for r in third.results} == {"aes1"}


def test_config_round_trip_and_errors():
    form = SiteForm.from_config(parse_config(CONFIG))
    assert parse_config(render_ini(form)).devices == form.devices
    for bad, msg in ((CONFIG.replace("type = sm", "type = smgr"), "type"),
                     (CONFIG.replace("[device sm1]", "[device AES1]"), "겹칩니다"),
                     (CONFIG.replace("[device sm1]", "[device aes1]"), "두 번"),
                     (CONFIG.replace("host = 192.0.2.40\n", ""), "주소와 계정"),
                     (CONFIG.replace("host = 192.0.2.40", "host = 192.0.2.40\npassword = x"), "password")):
        with pytest.raises(ConfigError, match=msg):
            parse_config(bad)
    with pytest.raises(ConfigError, match="공백"):
        validate(SiteForm(name="a", host="h", username="u", devices=[Device("x", "aes", "h\n[sat]", "u")]))


def test_cert_file_is_read_back():
    from pbx_ops.collect.certs import CertDate, item_summary, parse_summary, summary

    certs = [CertDate("/etc/opt/ecs/certs/web443/ID/server.crt", "CN=x", "ID", datetime(2027, 1, 10)),
             CertDate("/etc/opt/ecs/certs/web443/CA/a.crt", error="권한 없음")]
    back, day = parse_summary(summary(certs, WHEN))
    assert day == datetime(2026, 12, 28) and len(back) == 2
    item = item_summary(back, day)
    assert item.issues == 2 and "2027-01-10" in item.detail
