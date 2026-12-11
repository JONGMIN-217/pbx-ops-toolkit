import json
from datetime import datetime

import pytest

from pbx_ops.collect import ossi, safety
from pbx_ops.collect.cli import main as collect_main
from pbx_ops.collect.config import ConfigError, parse_config
from pbx_ops.collect.runner import collect, fields_header, file_stem
from pbx_ops.collect.sat import SatSession
from pbx_ops.collect.transport import CollectError, FakeTransport, ScriptedChannel

GREETING = "Avaya\r\nTerminal Type (513, 715, 4410, 4425, VT220, NTT, W2KTT, SUNT): [513] "
STATION_REPLY = (
    "clist station\n"
    "f8005ff00\t8004ff00\t8003ff00\t004fff00\n"
    "d5001\tS00001\tUser 01\t9611\n"
    "n\n"
    "d5002\tS00002\tUser 02\t9608\n"
    "t\n"
)
ALARM_REPLY = "cdisplay alarms\ne\tPERMISSION DENIED\nt\n"

CONFIG = """
[site]
name = site-a
host = 192.0.2.10
username = inspector

[sat]
terminal = ossi
commands =
    list station
    display alarms

[shell]
commands =
    df -h
"""


def make_transport(shell=None):
    ch = ScriptedChannel(GREETING, {
        "ossi": "\r\nt\n",
        "list station": STATION_REPLY,
        "display alarms": ALARM_REPLY,
        "logoff": "",
    })
    return FakeTransport(ch, shell if shell is not None else {"df -h": "Filesystem Size Used\n/dev/sda1 64G 20G\n"})


# ---------- 조회 명령 제한

@pytest.mark.parametrize("cmd", ["list station", "display alarms", "status trunk 1", "  LIST   station "])
def test_sat_allowed(cmd):
    assert safety.check_sat(cmd).lower().startswith(("list", "display", "status"))


@pytest.mark.parametrize("cmd", ["change station 5001", "busyout trunk 1", "add station next",
                                 "remove station 5001", "save translation", "reset system 4",
                                 "list station; change station 1", ""])
def test_sat_blocked(cmd):
    with pytest.raises(safety.NotAllowed):
        safety.check_sat(cmd)


@pytest.mark.parametrize("cmd", ["df -h", "chronyc sources -v", "tail -n 50 /var/log/messages", "cat /etc/hosts"])
def test_shell_allowed(cmd):
    assert safety.check_shell(cmd) == cmd


@pytest.mark.parametrize("cmd", ["rm -rf /", "df -h; reboot", "cat /etc/../root/x", "df -h | tee x",
                                 "echo $PATH", "tail -n 5 /x; ls", "shutdown -h now", "cat /etc/hosts > /tmp/x",
                                 "tail -n abc /x"])
def test_shell_blocked(cmd):
    with pytest.raises(safety.NotAllowed):
        safety.check_shell(cmd)


# ---------- 설정

def test_parse_config():
    cfg = parse_config(CONFIG)
    assert cfg.name == "site-a" and cfg.port == 5022 and cfg.terminal == "ossi"
    assert cfg.sat_commands == ["list station", "display alarms"]
    assert cfg.shell_commands == ["df -h"]


def test_config_rejects_change_command():
    with pytest.raises(ConfigError, match="change station"):
        parse_config(CONFIG.replace("display alarms", "change station 5001"))


def test_config_rejects_password():
    with pytest.raises(ConfigError, match="password"):
        parse_config(CONFIG.replace("username = inspector", "username = inspector\npassword = x"))


def test_config_rejects_bad_site_name():
    with pytest.raises(ConfigError):
        parse_config(CONFIG.replace("name = site-a", "name = ../x"))


# ---------- OSSI

def test_ossi_parse_records():
    res = ossi.parse_response(STATION_REPLY)
    assert res.command == "list station"
    assert res.field_ids == ["8005ff00", "8004ff00", "8003ff00", "004fff00"]
    assert res.records == [["5001", "S00001", "User 01", "9611"], ["5002", "S00002", "User 02", "9608"]]
    assert res.ok


def test_ossi_error():
    res = ossi.parse_response(ALARM_REPLY)
    assert not res.ok and "PERMISSION DENIED" in res.errors[0]


def test_ossi_request():
    assert ossi.build_request("list station") == "clist station\nt\n"


def test_fields_text_shape():
    res = ossi.parse_response(STATION_REPLY)
    text = ossi.to_fields_text(res, fields_header(datetime(2026, 12, 9, 23, 30)))
    lines = text.splitlines()
    assert lines[0] == "12-9-2026  11:30 PM  -  Report for Voice System name:"
    assert lines[1] == '"5001","S00001","User 01","9611"'


def test_file_stem():
    assert file_stem("display holiday-table 1") == "display_holiday_table_1"


# ---------- 세션·수집

def test_sat_session_login_and_run():
    t = make_transport()
    sess = SatSession(t.open_channel(), timeout=2)
    sess.login()
    raw, res = sess.run("list station")
    assert len(res.records) == 2
    assert t.channel.sent[0] == "ossi\r"


def test_sat_session_refuses_change():
    sess = SatSession(make_transport().open_channel(), timeout=2)
    with pytest.raises(safety.NotAllowed):
        sess.run("change station 5001")


def test_login_timeout():
    ch = ScriptedChannel("no prompt here", {})
    with pytest.raises(CollectError, match="시간 초과"):
        SatSession(ch, timeout=0.3).login()


def test_collect_writes_files(tmp_path):
    cfg = parse_config(CONFIG)
    t = make_transport()
    res = collect(cfg, t, tmp_path, now=datetime(2026, 12, 9, 23, 30), log=lambda m: None)
    out = tmp_path / "site-a" / "20261209_2330"
    assert res.out_dir == out
    assert (out / "list_station.txt").read_text(encoding="utf-8").count("\n") == 3
    assert (out / "list_station.ossi.txt").exists()
    assert not (out / "display_alarms.txt").exists()  # 오류 응답은 원문만 저장
    assert (out / "shell_df_h.txt").exists()
    assert [r.command for r in res.failed] == ["display alarms"]
    assert t.closed
    man = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert man["site"] == "site-a"
    dumped = json.dumps(man)
    assert "192.0.2.10" not in dumped and "inspector" not in dumped
    assert t.channel.sent[-1].startswith("clogoff")


def test_collect_shell_failure_continues(tmp_path):
    cfg = parse_config(CONFIG.replace("    df -h", "    df -h\n    uptime"))
    t = make_transport(shell={"uptime": "up 3 days"})
    res = collect(cfg, t, tmp_path, now=datetime(2026, 12, 9, 23, 30), log=lambda m: None)
    failed = {r.command for r in res.failed}
    assert "df -h" in failed and "uptime" not in failed


def test_collect_sat_login_failure(tmp_path):
    cfg = parse_config(CONFIG)
    t = FakeTransport(ScriptedChannel("", {}), {"df -h": "ok"})
    cfg.timeout = 0.3
    res = collect(cfg, t, tmp_path, now=datetime(2026, 12, 9, 23, 30), log=lambda m: None)
    assert {r.command for r in res.failed} == {"list station", "display alarms"}
    assert not {r.command for r in res.failed} & {"df -h"}


# ---------- CLI

def test_cli_dry_run(tmp_path, capsys):
    p = tmp_path / "site.ini"
    p.write_text(CONFIG, encoding="utf-8")
    assert collect_main(["--config", str(p), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "[sat] list station" in out and "[shell] df -h" in out


def test_cli_bad_config(tmp_path, capsys):
    p = tmp_path / "site.ini"
    p.write_text(CONFIG.replace("display alarms", "busyout station 5001"), encoding="utf-8")
    assert collect_main(["--config", str(p), "--dry-run"]) == 2
    assert "busyout" in capsys.readouterr().err


def test_cli_empty_password_env(tmp_path, monkeypatch):
    p = tmp_path / "site.ini"
    p.write_text(CONFIG, encoding="utf-8")
    monkeypatch.delenv("NO_SUCH_PW", raising=False)
    assert collect_main(["--config", str(p), "--password-env", "NO_SUCH_PW"]) == 2


def test_example_config_is_valid():
    from pathlib import Path

    from pbx_ops.collect.config import load_config

    cfg = load_config(Path(__file__).parent.parent / "samples" / "collect" / "site.example.ini")
    assert "list station" in cfg.sat_commands


def test_unified_cli_has_collect(tmp_path):
    from pbx_ops.cli import main

    p = tmp_path / "site.ini"
    p.write_text(CONFIG, encoding="utf-8")
    assert main(["collect", "--config", str(p), "--dry-run"]) == 0


@pytest.mark.parametrize("cmd", ["server", "statapp", "almdisplay", "almsummary"])
def test_cm_inspection_shell_commands_allowed(cmd):
    assert safety.check_shell(cmd) == cmd


@pytest.mark.parametrize("cmd", ["server -if", "statapp -c", "almdisplay; reboot", "tlscertmanage"])
def test_cm_shell_variants_blocked(cmd):
    with pytest.raises(safety.NotAllowed):
        safety.check_shell(cmd)
