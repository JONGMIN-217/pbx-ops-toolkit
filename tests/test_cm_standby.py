"""CM 이중화: Standby 에서는 server·statapp 만, SAT 명령은 Active 에서만.

출력 형식은 사내 이중화 CM 실출력(2026-12-28)이고 서버 이름은 가상이다."""

import os
import shutil
from datetime import datetime

import pytest

from pbx_ops import items
from pbx_ops.cm_shell import duplex
from pbx_ops.collect import shell
from pbx_ops.collect.config import ConfigError, parse_config
from pbx_ops.collect.runner import collect
from pbx_ops.collect.transport import FakeTransport
from pbx_ops.gui.model import build_view
from sunt_fake import FakeSuntChannel

WHEN = datetime(2026, 12, 28, 15, 0)
SERVER = """\
                                SERVER STATUS

                                Cluster ID: 001
                               Duplication: sw
                            Standby Busied? no
                         Standby Refreshed? yes
                         Standby Shadowing: on
                          Duplication Link: up
       Elapsed Time since Init/Interchange: 0d 01:57:45

               cm-a                                    cm-b

                ID: 001 (1)                             ID: 002 (2)
              Mode: Active                            Mode: Standby
      Major Alarms: no                        Major Alarms: no
      Minor Alarms: yes                       Minor Alarms: yes
Processor Ethernet: up                  Processor Ethernet: up
       PE Priority: high                       PE Priority: high
   Server Hardware: okay                   Server Hardware: okay
         Processes: okay                         Processes: okay
"""
ACTIVE = "Watchdog        17/17 UP\nTraceLogger      3/ 3 UP\nCommunicaMgr    88/88 UP\n"
STANDBY = "Watchdog        17/17 UP STANDBY\nTraceLogger      3/ 3 UP STANDBY\nCommunicaMgr    88/88 UP STANDBY\n"
CONFIG = """
[site]
name = lab
host = 192.0.2.10
username = u
timeout = 1
[sat]
commands =
    list station
[shell]
commands =
    df -h
[device cm2]
type = cm2
host = 192.0.2.11
username = u2
"""


def _cm(statapp):
    shell = {"server": SERVER, "df -h": "Filesystem Size Used Avail Use% Mounted on\n/dev/sda1 10G 1G 9G 10% /\n"}
    return FakeTransport(FakeSuntChannel(), {**shell, **({"statapp": statapp} if statapp else {})})


def _run(tmp_path, first, second, **kw):
    a, b, asked = _cm(first), _cm(second), []

    def connect(d):
        asked.append(d)
        return b

    res = collect(parse_config(CONFIG), a, tmp_path, now=WHEN, log=lambda m: None, connect=connect, **kw)
    return res, a, b, asked


def _sat_used(cm):
    return any("list station" in s for s in cm.channel.fake.sent)


def test_role():
    assert [duplex.role(t) for t in (ACTIVE, STANDBY, "", "garbage")] == ["active", "standby", "", ""]


def test_standby_runs_only_server_and_statapp(tmp_path):
    res, a, b, _ = _run(tmp_path, ACTIVE, STANDBY)
    assert res.counts()[1] == 0
    assert _sat_used(a) and not _sat_used(b)
    assert b.executed == ["server", "statapp"]
    rows = [i for i in build_view([str(p) for p in res.out_dir.glob("*.txt")]).items if "Standby" in i.item]
    assert [(i.item, i.status) for i in rows] == [("CM Standby (cm2)", "OK")]


def test_roles_swapped_after_interchange(tmp_path):
    res, a, b, asked = _run(tmp_path, STANDBY, ACTIVE)
    assert res.counts()[1] == 0
    assert _sat_used(b) and not _sat_used(a)
    assert a.executed == ["statapp", "server", "statapp"] and b.executed == ["df -h"]
    assert (asked[0].sat_port, asked[0].port, asked[0].login_key) == (5022, 22, "cm2")
    assert a.closed and b.closed
    assert (res.out_dir / "cm_standby_CM.txt").exists()
    assert res.state("cm2") == "완료"


def test_unknown_role_keeps_registered_order(tmp_path):
    res, a, b, _ = _run(tmp_path, "", STANDBY)
    assert _sat_used(a) and not _sat_used(b)


def test_sat_is_not_run_on_standby_when_active_is_not_selected(tmp_path):
    res, a, b, _ = _run(tmp_path, STANDBY, ACTIVE, only={""})
    assert not _sat_used(a) and not b.executed
    assert "Standby" in next(r.error for r in res.results if r.kind == "sat")


def test_single_cm_site_is_not_asked_for_its_role(tmp_path):
    a = _cm(STANDBY)
    collect(parse_config(CONFIG.split("[device")[0]), a, tmp_path, now=WHEN, log=lambda m: None)
    assert _sat_used(a) and a.executed == ["df -h"]


@pytest.mark.parametrize("text, reason", [
    (SERVER + STANDBY.replace("3/ 3 UP STANDBY", "0/ 3 DOWN"), "TraceLogger 0/3 DOWN"),
    (SERVER.replace("Mode: Active", "Mode: Standby") + STANDBY, "한 대씩이 아님"),
    (SERVER.replace("Link: up", "Link: down") + STANDBY, "Duplication Link"),
    (SERVER + ACTIVE, "Active 로 동작 중"),
    (STANDBY, "server 결과를 읽지 못함"),
    ("알 수 없는 출력", "statapp 결과를 읽지 못함"),
])
def test_problem_is_reported(text, reason):
    item = items.other_item("cm_standby_cm2.txt", text, WHEN)
    assert item.status == "확인필요" and reason in item.detail


def test_only_one_standby():
    with pytest.raises(ConfigError, match="한 대만"):
        parse_config(CONFIG + "[device cm3]\ntype = cm2\nhost = 192.0.2.12\nusername = u\n")


class NoPath(FakeTransport):
    """화면 없는 접속에서는 CM 명령을 못 찾는 서버. found: 'path' | 'login' | '' (어디에도 없음)."""

    def __init__(self, found):
        super().__init__(FakeSuntChannel(), {"server": SERVER, "statapp": STANDBY})
        self.found = found

    def exec(self, command, timeout):
        self.executed.append(command)
        name = next(c for c in self.shell if c in command)
        how = "login" if "bash -lc" in command else "path"
        if self.found == how and "PATH=" in command:
            return f"배너\n__PBX_OPS__\n{self.shell[name]}\n[stderr]\nstty: 오류\n"
        return ("__PBX_OPS__\n" if "PATH=" in command else "\n[stderr]\n") + f"bash: {name}: command not found\n"


@pytest.mark.parametrize("found, tries", [("path", 2), ("login", 3)])
def test_command_path_is_added_when_not_found(found, tries):
    cm = NoPath(found)
    assert shell.exec_command(cm, "statapp", 1).strip() == STANDBY.strip()
    assert len(cm.executed) == tries


def test_missing_command_is_a_failure(tmp_path):
    a, b = _cm(ACTIVE), NoPath("")
    a.shell["df -h"] = "\n[stderr]\nbash: df: command not found\n"
    a.exec = lambda c, t, real=a.exec: real("df -h" if "df -h" in c else c, t)
    res = collect(parse_config(CONFIG), a, tmp_path, now=WHEN, log=lambda m: None, connect=lambda d: b)
    bad = {r.command for r in res.results if not r.ok}
    assert bad == {"df -h", "server", "statapp"}


@pytest.mark.skipif(os.name == "nt" or not shutil.which("timeout"), reason="bash 필요")
def test_retry_runs_in_a_real_shell(tmp_path, monkeypatch):
    """다시 실행하는 명령 줄이 실제 bash 에서 그대로 동작하는지."""
    import subprocess

    (tmp_path / "statapp").write_text("#!/bin/bash\necho 'Watchdog 17/17 UP'\n")
    (tmp_path / "statapp").chmod(0o755)
    monkeypatch.setattr(shell, "_CM_PATH", f'PATH="$PATH:{tmp_path}"')

    class Real:
        skip_path = False

        def exec(self, command, timeout):
            if self.skip_path and command.startswith("PATH="):
                return ""
            r = subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=20)
            return r.stdout + (f"\n[stderr]\n{r.stderr}" if r.stderr.strip() else "")

    t = Real()
    assert shell.exec_command(t, "statapp", 5) == "Watchdog 17/17 UP\n"
    t.skip_path = True
    assert shell.exec_command(t, "statapp", 5) == "Watchdog 17/17 UP\n"


def _item(name, text):
    return items.other_item(name, text, WHEN)


def test_active_server_items():
    assert (_item("shell_server.txt", SERVER).status, _item("shell_statapp.txt", ACTIVE).status) == ("OK", "OK")


@pytest.mark.parametrize("name, text, reason", [
    ("shell_server.txt", SERVER.replace("Busied? no", "Busied? yes"), "Standby Busied: yes"),
    ("shell_server.txt", SERVER.replace("Refreshed? yes", "Refreshed? no"), "Standby Refreshed: no"),
    ("shell_server.txt", SERVER.replace("Major Alarms: no", "Major Alarms: yes", 1), "Major Alarms: yes/no"),
    ("shell_server.txt", SERVER.replace("Standby Shadowing: on", ""), "Standby Shadowing 을 읽지 못함"),
    ("shell_statapp.txt", STANDBY, "Active 가 아니라 Standby"),
    ("shell_statapp.txt", ACTIVE.replace("88/88", "80/88"), "CommunicaMgr 80/88 UP"),
    ("shell_statapp.txt", "Watchdog  17/17 UP\n", "CommunicaMgr 줄이 없음"),
])
def test_active_problem_is_reported(name, text, reason):
    item = _item(name, text)
    assert item.status == "확인필요" and reason in item.detail


ALARMS = """\
CommunicaMgr ALARMS
===================

No CommunicaMgr Alarms

SERVER ALARMS
=============

ID   Source     EvtID  Lvl  Ack  Date
0    _PE        2      MIN  Y    Mon Dec 28 13:52:41 KST 2026
"""


@pytest.mark.parametrize("text, status", [
    (ALARMS, "OK"),
    (ALARMS.replace("MIN", "MAJ"), "확인필요"),
    (ALARMS.replace("No CommunicaMgr Alarms", "알 수 없는 줄"), "확인필요"),
    (ALARMS[:ALARMS.index("SERVER")], "확인필요"),
])
def test_almdisplay(text, status):
    assert _item("shell_almdisplay.txt", text).status == status


MGR_ALARMS = ALARMS.replace("No CommunicaMgr Alarms\n", """\
ID   MO         Source     On Bd  Lvl  Ack  Date
1    MG-DS1     001V7      y      MIN  Y    Mon Dec 21 15:16:12 KST 2026
2    MG-DS1     001V6      y      MIN  Y    Mon Dec 21 15:16:12 KST 2026
""")


@pytest.mark.parametrize("text, status, word", [
    (MGR_ALARMS, "OK", "CommunicaMgr MAJOR 외 2건"),
    (MGR_ALARMS.replace("MIN", "MAJ", 1), "확인필요", "CommunicaMgr MAJOR 1건"),
    (MGR_ALARMS.replace("001V7      y      MIN", "001V7      y      ???"), "확인필요", "해석 못 한 줄 1개"),
])
def test_almdisplay_communicamgr_table(text, status, word):
    item = _item("shell_almdisplay.txt", text)
    assert item.status == status and word in item.detail


def test_screen_only_lines_are_read():
    """자동 수집 화면에만 있고 ASA 저장 파일에는 없는 줄 (실장비 2026-12-28)."""
    from pbx_ops.cm_sat import analyze_text

    health = "status health\n   OCC:   0%\n   ALARMS:Maj:   {}   Min:   1  Wrn:  20\n   Logins:01 BUSYOUT:Trk:   0  Stn:   0 Oth:   0\n"
    ok, bad = analyze_text(health.format(0)), analyze_text(health.format(2))
    assert not ok.parsed["status health"].unparsed and not ok.findings
    assert bad.findings[0].item == "MAJOR 알람"
    soft = analyze_text("list configuration software-versions\n      SOFTWARE VERSIONS\n    SOFTWARE VERSION\n       Memory Resident: R020\n")
    assert not soft.parsed["list configuration software"].unparsed
    mg = analyze_text("status media-gateways\n  ALARM SUMMARY    BUSY-OUT SUMMARY     H.248 LINK SUMMARY\n    Major:    0       Trunks:    0\n  1  0| 0| 2|up\n")
    assert not mg.parsed["status media-gateways"].unparsed


@pytest.mark.parametrize("output, ok", [
    ("/etc/opt/ecs/certs/CA/all-ca.crt\n", True),
    ("Sorry, user inspector is not allowed to execute this\n", False),
    ("", False),
])
def test_aliased_command_runs_by_its_real_path(output, ok):
    """tlscertmanage 는 CM 에 별칭으로 등록돼 있다 (사내 CM 2026-12-28)."""
    real = "sudo /opt/ecs/sys/tlscertmanage -l"
    cm = FakeTransport(FakeSuntChannel(), {real: output})
    if ok:
        assert shell.exec_command(cm, "tlscertmanage -l", 1) == output
    else:
        with pytest.raises(shell.CollectError, match="not allowed|출력 없음"):
            shell.exec_command(cm, "tlscertmanage -l", 1)
    assert cm.executed == [real]
