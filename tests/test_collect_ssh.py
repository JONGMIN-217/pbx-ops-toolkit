"""paramiko 실제 경로 테스트: 로컬 가상 SSH 서버(가짜 CM)에 접속. paramiko 없으면 건너뜀."""

import errno
import socket
import threading
from datetime import datetime

import pytest

paramiko = pytest.importorskip("paramiko")

from pbx_ops.collect import shell  # noqa: E402
from pbx_ops.collect.config import parse_config  # noqa: E402
from pbx_ops.collect.runner import collect  # noqa: E402
from pbx_ops.collect.transport import CollectError, ParamikoTransport  # noqa: E402

USER, PW = "inspector", "test-only"
OSSI = {
    "clist station": "clist station\nf8005ff00\t8004ff00\nd5001\tS00001\nn\nd5002\tS00002\nt\n",
}


class FakeCM(paramiko.ServerInterface):
    def __init__(self):
        self.ready = {}  # chanid -> (Event, exec 명령 또는 None)

    def check_auth_password(self, username, password):
        return paramiko.AUTH_SUCCESSFUL if (username, password) == (USER, PW) else paramiko.AUTH_FAILED

    def get_allowed_auths(self, username):
        return "password"

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED

    def check_channel_pty_request(self, *a):
        return True

    def _slot(self, channel):
        return self.ready.setdefault(channel.get_id(), [threading.Event(), None])

    def check_channel_shell_request(self, channel):
        self._slot(channel)[0].set()
        return True

    def check_channel_exec_request(self, channel, command):
        slot = self._slot(channel)
        slot[1] = command.decode()
        slot[0].set()
        return True


def _sat_loop(chan):
    chan.sendall(b"Terminal Type (513, 715, 4410, 4425, VT220, NTT, W2KTT, SUNT): [513] ")
    buf = b""
    while True:
        data = chan.recv(1024)
        if not data:
            return
        buf += data
        if b"\r" in buf and buf.strip() == b"ossi":
            chan.sendall(b"\r\nt\n")
            buf = b""
        while b"\nt\n" in buf:
            req, buf = buf.split(b"\nt\n", 1)
            first = req.decode().split("\n")[0]
            if first == "clogoff":
                chan.close()
                return
            chan.sendall(OSSI.get(first, f"{first}\ne\tunknown\nt\n").encode())


MODE = {"sat": "ossi", "sudo": PW}
SENT = []  # sudo 가 받은 비밀번호


def _sudo(chan, command):
    """sudo 처럼: 비밀번호를 묻고, 틀리면 다시 묻는다. MODE["sudo"] 가 None 이면 묻지 않는다."""
    prompt = command.split()[2]
    if MODE["sudo"] is not None:
        chan.sendall(b"\r\nWe trust you have received the usual lecture\r\n\r\n" + prompt.encode())
        while True:
            line = b""
            while not line.endswith(b"\n"):
                data = chan.recv(100)
                if not data:
                    return
                line += data
            SENT.append(line.decode().strip())
            if SENT[-1] == MODE["sudo"]:
                chan.sendall(b"\r\n")
                break
            chan.sendall(b"\r\nSorry, try again.\r\n" + prompt.encode())
    chan.sendall(b"1. /etc/aaa/CA/smgrCA.crt\r\n   issuer\r\n")


def _sunt_loop(chan):
    import re

    from sunt_fake import FakeSunt

    fake = FakeSunt()
    chan.sendall(fake.greeting().encode("latin-1"))
    buf = ""
    while not fake.closed:
        data = chan.recv(1024)
        if not data:
            return
        buf += data.decode("latin-1")
        while True:
            m = re.match(r"\x1b\[\d+~", buf)
            if m:
                tok, buf = m.group(0), buf[m.end():]
            elif "\r" in buf:
                i = buf.index("\r") + 1
                tok, buf = buf[:i], buf[i:]
            else:
                break
            chan.sendall(fake.feed(tok).encode("latin-1"))
    chan.close()


def _serve(sock, key):
    while True:
        try:
            conn, _ = sock.accept()
        except OSError:
            return
        t = paramiko.Transport(conn)
        t.add_server_key(key)
        server = FakeCM()
        try:
            t.start_server(server=server)
        except Exception:
            continue

        def handle(chan, server):
            ev, _ = server._slot(chan)
            ev.wait(5)
            cmd = server._slot(chan)[1]
            if cmd and cmd.startswith("sudo "):
                _sudo(chan, cmd)
                chan.close()
            elif cmd:
                chan.sendall(f"output of {cmd}\n".encode())
                chan.send_exit_status(0)
                chan.close()
            elif MODE["sat"] == "sunt":
                _sunt_loop(chan)
            else:
                _sat_loop(chan)

        def accept_loop(t=t, server=server):
            while t.is_active():
                chan = t.accept(1)
                if chan is not None:
                    threading.Thread(target=handle, args=(chan, server), daemon=True).start()

        threading.Thread(target=accept_loop, daemon=True).start()


@pytest.fixture
def fake_cm():
    key = paramiko.RSAKey.generate(2048)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(5)
    threading.Thread(target=_serve, args=(sock, key), daemon=True).start()
    yield sock.getsockname()[1]
    sock.close()


CONFIG = """
[site]
name = lab
host = 127.0.0.1
username = inspector
port = {port}
shell_port = {port}
host_key = accept-new
timeout = 5
[sat]
terminal = ossi
commands =
    list station
[shell]
commands =
    df -h
"""


def test_collect_over_real_ssh(fake_cm, tmp_path):
    cfg = parse_config(CONFIG.format(port=fake_cm))
    kh = tmp_path / "known_hosts"
    t = ParamikoTransport(cfg.host, cfg.username, PW, cfg.port, cfg.shell_port, cfg.host_key, str(kh), 5)
    res = collect(cfg, t, tmp_path / "out", now=datetime(2026, 12, 9, 23, 30), log=lambda m: None)
    assert not res.failed, res.failed
    text = (res.out_dir / "list_station.txt").read_text(encoding="utf-8")
    assert '"5001","S00001"' in text
    assert "output of df -h" in (res.out_dir / "shell_df_h.txt").read_text(encoding="utf-8")
    assert kh.exists()  # 처음 본 호스트 키 저장


def test_wrong_password(fake_cm, tmp_path):
    t = ParamikoTransport("127.0.0.1", USER, "wrong", fake_cm, fake_cm, "accept-new", None, 5)
    with pytest.raises(CollectError, match="로그인 실패"):
        t.exec("df -h", 5)


def test_strict_unknown_host(fake_cm, tmp_path):
    t = ParamikoTransport("127.0.0.1", USER, PW, fake_cm, fake_cm, "strict", str(tmp_path / "kh"), 5)
    with pytest.raises(CollectError, match="접속 실패"):
        t.exec("df -h", 5)


def test_ask_declined(fake_cm, tmp_path):
    t = ParamikoTransport("127.0.0.1", USER, PW, fake_cm, fake_cm, "ask", None, 5, confirm=lambda m: False)
    with pytest.raises(CollectError):
        t.exec("df -h", 5)


def test_collect_sunt_over_real_ssh(fake_cm, tmp_path, monkeypatch):
    monkeypatch.setitem(MODE, "sat", "sunt")
    cfg = parse_config(CONFIG.format(port=fake_cm).replace("terminal = ossi", "terminal = sunt"))
    t = ParamikoTransport(cfg.host, cfg.username, PW, cfg.port, cfg.shell_port, cfg.host_key,
                          str(tmp_path / "kh"), 5)
    res = collect(cfg, t, tmp_path / "out", now=datetime(2026, 12, 10, 11, 0), log=lambda m: None)
    assert not res.failed, res.failed
    text = (res.out_dir / "list_station.txt").read_text(encoding="utf-8")
    assert "STATIONS" in text and "User 06" in text and text.count("Ext/") == 2


def _closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_refused_port_is_tried_once(monkeypatch):
    from pbx_ops.collect import transport as tr

    calls, real = [], tr.open_socket
    monkeypatch.setattr(tr, "open_socket", lambda *a: calls.append(a) or real(*a))
    port = _closed_port()
    t = ParamikoTransport("127.0.0.1", USER, PW, port, port, "accept-new", None, 5)
    for _ in range(3):
        with pytest.raises(CollectError, match="접속 거부"):
            t.exec("df -h", 5)
    assert len(calls) == 1


def test_login_failure_is_not_repeated_on_other_port(fake_cm, monkeypatch):
    from pbx_ops.collect import transport as tr

    t = ParamikoTransport("127.0.0.1", USER, "wrong", fake_cm, fake_cm + 1, "accept-new", None, 5)
    with pytest.raises(CollectError, match="로그인 실패"):
        t.open_channel()
    monkeypatch.setattr(tr, "open_socket", lambda *a: pytest.fail("다시 접속함"))
    with pytest.raises(CollectError, match="로그인 실패"):
        t.exec("df -h", 5)


def test_timeout_message_points_to_address():
    from pbx_ops.collect.transport import connect_reason

    e = OSError(10060, "x")
    assert "장비 주소부터 확인" in connect_reason(5022, e) and "5022" in connect_reason(5022, e)
    assert "장비 주소부터 확인" in connect_reason(22, TimeoutError("timed out"))


def test_stop_while_waiting_for_login():
    """TCP 는 열리지만 SSH 응답이 없는 장비: 중지하면 바로 끝난다."""
    import time

    from pbx_ops.collect.transport import Stopped

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        stop = threading.Event()
        t = ParamikoTransport("127.0.0.1", USER, PW, 1, s.getsockname()[1], "accept-new", None, 10, stop=stop)
        threading.Timer(0.3, stop.set).start()
        begin = time.monotonic()
        with pytest.raises(Stopped):
            t.exec("df -h", 10)
        assert time.monotonic() - begin < 4


def test_stop_while_connecting(monkeypatch):
    from pbx_ops.collect import transport as tr

    monkeypatch.setattr(tr.select, "select", lambda *a: ([], [], []))  # 응답 없는 주소
    monkeypatch.setattr(tr.socket.socket, "connect_ex", lambda self, addr: errno.EINPROGRESS, raising=False)
    left = iter([False, False, True])
    with pytest.raises(tr.Stopped):
        tr.open_socket("127.0.0.1", 9, 5, lambda: next(left))
    with pytest.raises(TimeoutError):
        tr.open_socket("127.0.0.1", 9, 0.05, lambda: False)


@pytest.mark.parametrize("asks, sent", [(PW, [PW]), (None, [])])
def test_sudo_uses_the_login_password_only_when_asked(fake_cm, monkeypatch, asks, sent):
    monkeypatch.setitem(MODE, "sudo", asks)
    SENT.clear()
    t = ParamikoTransport("127.0.0.1", USER, PW, fake_cm, fake_cm, "accept-new", None, 5)
    assert shell.exec_command(t, "tlscertmanage -l", 5) == "1. /etc/aaa/CA/smgrCA.crt\n   issuer\n"
    assert SENT == sent


def test_wrong_sudo_password_is_sent_once(fake_cm, monkeypatch):
    monkeypatch.setitem(MODE, "sudo", "다른 비밀번호")
    SENT.clear()
    t = ParamikoTransport("127.0.0.1", USER, PW, fake_cm, fake_cm, "accept-new", None, 5)
    with pytest.raises(CollectError, match="sudo 비밀번호가 맞지 않음") as e:
        shell.exec_command(t, "tlscertmanage -l", 5)
    assert SENT == [PW] and PW not in str(e.value)
