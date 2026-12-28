"""SSH 접속 계층. 실제 접속은 paramiko(선택 설치), 테스트는 모의 채널.

Channel: 대화형 채널 (SAT 세션용) - send / read_until
Transport: open_channel() (SAT 포트), exec(cmd) (셸 포트), close()
"""

from __future__ import annotations

import errno
import re
import select
import socket
import threading
import time
from typing import Callable, Protocol

CONNECT_TIMEOUT = 10.0  # TCP 연결 대기 (초). 윈도우 기본 21초를 다 기다리지 않는다
STOP_GRACE = 3.0        # [중지] 뒤 화면 정리(취소 키·logoff)에 쓰는 시간


class CollectError(RuntimeError):
    pass


class ConnectError(CollectError):
    """장비에 붙지 못함. 같은 접속을 명령마다 되풀이하지 않는다."""


class Stopped(CollectError):
    """사용자가 [중지]를 누름."""

    def __init__(self, msg: str = "사용자가 중지함") -> None:
        super().__init__(msg)


def connect_reason(port: int, exc: OSError) -> str:
    """TCP 연결 실패를 사람이 볼 한 줄로. 모두 로그인 전 단계라 계정·비밀번호와 무관하다."""
    code = getattr(exc, "winerror", None) or exc.errno
    if isinstance(exc, socket.gaierror):
        return "주소를 찾을 수 없음: 사이트 설정의 주소를 확인하세요"
    if isinstance(exc, TimeoutError) or code in (errno.ETIMEDOUT, 10060):
        return (f"{port} 포트 응답 없음: 로그인 전 단계라 계정 문제는 아닙니다. "
                "사이트 설정의 장비 주소부터 확인하고, 맞으면 망 연결(VPN 등)과 방화벽을 확인하세요")
    if code in (errno.ECONNREFUSED, 10061):
        return f"{port} 포트 접속 거부: 장비까지는 닿았습니다. 포트 번호와 장비의 SSH 허용 설정을 확인하세요"
    if code in (errno.ENETUNREACH, errno.EHOSTUNREACH, 10051, 10065):
        return f"장비로 가는 경로 없음 (포트 {port}): 이 PC의 망 연결과 주소를 확인하세요"
    return f"접속 실패 (포트 {port}): {exc}"


def open_socket(host: str, port: int, timeout: float, stopped: Callable[[], bool]) -> socket.socket:
    """기다리는 동안에도 중지할 수 있는 TCP 연결."""
    last: OSError = TimeoutError("timed out")
    deadline = time.monotonic() + timeout
    for family, kind, proto, _, addr in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        s = socket.socket(family, kind, proto)
        try:
            s.setblocking(False)
            code = s.connect_ex(addr)
            if code not in (0, errno.EINPROGRESS, errno.EWOULDBLOCK, 10035):
                raise OSError(code, errno.errorcode.get(code, str(code)))
            while True:
                if stopped():
                    raise Stopped()
                # 윈도우는 연결 실패를 세 번째 목록(예외)으로 알려 준다
                _, ok, bad = select.select([], [s], [s], 0.2)
                if ok or bad:
                    code = s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
                    if code:
                        raise OSError(code, errno.errorcode.get(code, str(code)))
                    s.setblocking(True)
                    return s
                if time.monotonic() >= deadline:
                    raise TimeoutError("timed out")
        except OSError as e:
            s.close()
            last = e
        except Stopped:
            s.close()
            raise
    raise last


class NoReply(CollectError):
    """응답 대기 시간 초과. received: 그때까지 받은 원문."""

    def __init__(self, received: str, message: str):
        super().__init__(message)
        self.received = received


class Channel:
    """수신 버퍼를 가진 대화형 채널 기본형. 하위 클래스는 _send / _recv 만 구현."""

    def __init__(self) -> None:
        self._buf = ""
        self.stopped: Callable[[], bool] = lambda: False

    def _send(self, data: str) -> None:  # pragma: no cover - 하위 구현
        raise NotImplementedError

    def _recv(self, wait: float) -> str:  # pragma: no cover - 하위 구현
        raise NotImplementedError

    def close(self) -> None:
        pass

    def send(self, data: str) -> None:
        self._send(data)

    def read_until(self, done: Callable[[str], bool], timeout: float) -> str:
        """done(누적 텍스트) 이 참이 되거나 timeout 까지 읽고 버퍼를 비운다."""
        deadline = time.monotonic() + timeout
        stopping = False
        while not done(self._buf):
            if not stopping and self.stopped():
                stopping = True
                deadline = min(deadline, time.monotonic() + STOP_GRACE)
            left = deadline - time.monotonic()
            if left <= 0:
                out, self._buf = self._buf, ""
                if stopping:
                    raise Stopped()
                raise NoReply(out, f"응답 대기 시간 초과 ({timeout:.0f}초). 받은 내용 끝부분: '{readable(out)[-120:]}'")
            chunk = self._recv(min(left, 0.5))
            if chunk:
                self._buf += chunk
        out, self._buf = self._buf, ""
        return out

    def drain(self, settle: float) -> str:
        """settle 초 동안 조용해질 때까지 이어 오는 내용을 마저 받는다."""
        end = time.monotonic() + settle
        out = ""
        while time.monotonic() < end:
            chunk = self._recv(0.05)
            if chunk:
                out += chunk
                end = time.monotonic() + settle
        return out


_ESC = re.compile(r"\x1b(?:\[[0-9;?<]*[@-~]|.)")


def readable(raw: str) -> str:
    """제어 문자를 빼고 빈칸을 하나로 줄인 글자 (오류 문구·화면 종류 확인용)."""
    return " ".join(_ESC.sub(" ", raw).split())


SUDO_PROMPT = "PBX_OPS_SUDO:"  # sudo 가 비밀번호를 묻는 것을 다른 출력과 헷갈리지 않게


class Transport(Protocol):
    def open_channel(self) -> Channel: ...

    def exec(self, command: str, timeout: float) -> str: ...

    def exec_sudo(self, command: str, timeout: float) -> str: ...

    def close(self) -> None: ...


# ---------------------------------------------------------------- paramiko

class _ParamikoChannel(Channel):
    def __init__(self, chan) -> None:
        super().__init__()
        self._chan = chan

    def _send(self, data: str) -> None:
        self._chan.sendall(data.encode("ascii", "replace"))

    def _recv(self, wait: float) -> str:
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if self._chan.recv_ready():
                return self._chan.recv(65536).decode("latin-1")
            if self._chan.closed or self._chan.exit_status_ready():
                raise CollectError("장비가 접속을 끊었습니다")
            time.sleep(0.05)
        return ""

    def close(self) -> None:
        self._chan.close()


class ParamikoTransport:
    """paramiko 기반 실제 접속. 비밀번호는 메모리에만 두고 파일에 쓰지 않는다."""

    def __init__(self, host: str, username: str, password: str, sat_port: int, shell_port: int,
                 host_key: str = "ask", known_hosts: str | None = None, timeout: float = 30.0,
                 confirm: Callable[[str], bool] | None = None,
                 stop: threading.Event | None = None) -> None:
        try:
            import paramiko  # 선택 의존성
        except ImportError as e:  # pragma: no cover - 환경 의존
            raise CollectError("paramiko 가 없습니다: pip install paramiko (exe 에는 포함)") from e
        self._pm = paramiko
        self.host, self.username, self._password = host, username, password
        self.sat_port, self.shell_port = sat_port, shell_port
        self.host_key, self.known_hosts, self.timeout = host_key, known_hosts, timeout
        self._confirm = confirm
        self._clients: dict[int, object] = {}
        self._stop = stop or threading.Event()
        self._errors: dict[int, str] = {}  # 포트 → 접속 실패 이유
        self._auth_error = ""              # 로그인 실패는 포트와 관계없이 다시 시도하지 않음 (계정 잠금 방지)

    def _policy(self):
        pm = self._pm
        transport = self

        class _Ask(pm.MissingHostKeyPolicy):
            def missing_host_key(self, client, hostname, key):
                fp = key.get_fingerprint().hex(":")
                msg = f"처음 접속하는 장비입니다 {hostname} {key.get_name()} {fp}"
                if transport.host_key == "accept-new" or (transport._confirm and transport._confirm(msg)):
                    client.get_host_keys().add(hostname, key.get_name(), key)
                    if transport.known_hosts:
                        client.save_host_keys(transport.known_hosts)
                    return
                raise CollectError("호스트 키를 확인하지 않아 접속을 중단했습니다")

        return pm.RejectPolicy() if self.host_key == "strict" else _Ask()

    def _client(self, port: int):
        if port in self._clients:
            return self._clients[port]
        if self._stop.is_set():
            raise Stopped()
        if self._auth_error or port in self._errors:
            raise ConnectError(self._auth_error or self._errors[port])
        try:
            self._clients[port] = self._connect(port)
        except Stopped:
            raise
        except ConnectError as e:
            self._errors[port] = str(e)
            raise
        return self._clients[port]

    def _connect(self, port: int):
        import os

        c = self._pm.SSHClient()
        if self.known_hosts and os.path.exists(self.known_hosts):
            c.load_host_keys(self.known_hosts)
        c.set_missing_host_key_policy(self._policy())
        try:
            sock = open_socket(self.host, port, min(self.timeout, CONNECT_TIMEOUT), self._stop.is_set)
        except OSError as e:
            raise ConnectError(connect_reason(port, e)) from e
        done = threading.Event()

        def close_on_stop() -> None:  # 로그인 응답을 기다리는 중에도 중지
            while not done.wait(0.2):
                if self._stop.is_set():
                    sock.close()
                    return

        threading.Thread(target=close_on_stop, daemon=True).start()
        try:
            c.connect(self.host, port=port, username=self.username, password=self._password, sock=sock,
                      timeout=self.timeout, allow_agent=False, look_for_keys=False)
        except Exception as e:
            c.close()
            sock.close()
            if self._stop.is_set():
                raise Stopped() from e
            if isinstance(e, self._pm.AuthenticationException):
                self._auth_error = "로그인 실패 (계정/비밀번호 확인)"
                raise ConnectError(self._auth_error) from e
            if isinstance(e, CollectError):  # 호스트 키를 확인하지 않음
                raise ConnectError(str(e)) from e
            if isinstance(e, (OSError, EOFError, self._pm.SSHException)):
                raise ConnectError(f"SSH 접속 실패 (포트 {port}): {e}") from e
            raise
        finally:
            done.set()
        return c

    def open_channel(self) -> Channel:
        client = self._client(self.sat_port)
        try:
            chan = _ParamikoChannel(client.invoke_shell(term="vt100", width=200, height=1000))
        except (OSError, EOFError, self._pm.SSHException) as e:
            raise CollectError(f"화면을 열지 못함: {e}") from e
        chan.stopped = self._stop.is_set
        return chan

    def exec(self, command: str, timeout: float) -> str:
        client = self._client(self.shell_port)
        got, errs = b"", b""
        try:
            chan = client.exec_command(command, timeout=timeout)[1].channel
            deadline = time.monotonic() + timeout
            while True:
                if self._stop.is_set():
                    chan.close()
                    raise Stopped()
                more = False
                while chan.recv_ready():
                    got, more = got + chan.recv(65536), True
                while chan.recv_stderr_ready():
                    errs, more = errs + chan.recv_stderr(65536), True
                if more:
                    deadline = time.monotonic() + timeout
                    continue
                if chan.eof_received or chan.closed:
                    if not chan.recv_ready() and not chan.recv_stderr_ready():
                        break
                    continue
                if time.monotonic() >= deadline:
                    chan.close()
                    raise CollectError(f"응답 대기 시간 초과 ({timeout:.0f}초)")
                time.sleep(0.05)
        except (OSError, EOFError, self._pm.SSHException) as ex:
            raise CollectError(f"명령 실행 실패: {ex}") from ex
        text, e = got.decode("utf-8", "replace"), errs.decode("utf-8", "replace")
        return text + (f"\n[stderr]\n{e}" if e.strip() else "")

    def exec_sudo(self, command: str, timeout: float) -> str:
        """sudo 로 실행한다. sudo 가 비밀번호를 물을 때만 로그인 비밀번호를 한 번 보낸다 (틀려도 다시 보내지 않음: 계정 잠금 방지).

        PuTTY 로 치는 것과 같게 터미널을 붙인다. 이때 sudo 는 입력한 비밀번호를 화면에 되돌리지 않는다."""
        client = self._client(self.shell_port)
        got, sent = b"", False
        prompt = SUDO_PROMPT.encode()
        try:
            chan = client.get_transport().open_session(timeout=timeout)
            try:
                chan.get_pty(term="vt100", width=200, height=1000)
                chan.exec_command(f"sudo -p {SUDO_PROMPT} {command}")
                deadline = time.monotonic() + timeout
                while True:
                    if self._stop.is_set():
                        raise Stopped()
                    if chan.recv_ready():
                        got += chan.recv(65536)
                        deadline = time.monotonic() + timeout
                        if got.count(prompt) > 1:
                            raise CollectError("sudo 비밀번호가 맞지 않음 (로그인 비밀번호를 보냄)")
                        if prompt in got and not sent:
                            chan.sendall(self._password.encode("utf-8") + b"\n")
                            sent = True
                        continue
                    if (chan.eof_received or chan.closed) and not chan.recv_ready():
                        break
                    if time.monotonic() >= deadline:
                        raise CollectError(f"응답 대기 시간 초과 ({timeout:.0f}초)")
                    time.sleep(0.05)
            finally:
                chan.close()
        except (OSError, EOFError, self._pm.SSHException) as ex:
            raise CollectError(f"명령 실행 실패: {ex}") from ex
        return got.split(prompt)[-1].decode("utf-8", "replace").replace("\r\n", "\n").lstrip("\n")

    def close(self) -> None:
        for c in self._clients.values():
            c.close()
        self._clients.clear()
        self._password = ""


# ---------------------------------------------------------------- 모의 (테스트·데모용)

class ScriptedChannel(Channel):
    """보낸 내용에 맞춰 준비된 응답을 돌려주는 모의 SAT 채널."""

    def __init__(self, greeting: str, replies: dict[str, str]) -> None:
        super().__init__()
        self._pending = greeting
        self.replies = replies
        self.sent: list[str] = []

    def _send(self, data: str) -> None:
        self.sent.append(data)
        first = data.split("\n", 1)[0].strip()
        key = first[1:] if first.startswith("c") else first
        self._pending += self.replies.get(key, self.replies.get("*", ""))

    def _recv(self, wait: float) -> str:
        out, self._pending = self._pending, ""
        return out


class FakeTransport:
    def __init__(self, channel: ScriptedChannel, shell: dict[str, str] | None = None) -> None:
        self.channel = channel
        self.shell = shell or {}
        self.executed: list[str] = []
        self.closed = False

    def open_channel(self) -> Channel:
        return self.channel

    def exec(self, command: str, timeout: float) -> str:
        self.executed.append(command)
        if command not in self.shell:
            raise CollectError(f"모의 응답 없음: {command}")
        return self.shell[command]

    def exec_sudo(self, command: str, timeout: float) -> str:
        return self.exec("sudo " + command, timeout)

    def close(self) -> None:
        self.closed = True
