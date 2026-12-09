"""SSH 접속 계층. 실제 접속은 paramiko(선택 설치), 테스트는 모의 채널.

Channel: 대화형 채널 (SAT 세션용) - send / read_until
Transport: open_channel() (SAT 포트), exec(cmd) (셸 포트), close()
"""

from __future__ import annotations

import time
from typing import Callable, Protocol


class CollectError(RuntimeError):
    pass


class Channel:
    """수신 버퍼를 가진 대화형 채널 기본형. 하위 클래스는 _send / _recv 만 구현."""

    def __init__(self) -> None:
        self._buf = ""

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
        while not done(self._buf):
            left = deadline - time.monotonic()
            if left <= 0:
                out, self._buf = self._buf, ""
                raise CollectError(f"응답 대기 시간 초과 ({timeout:.0f}초). 받은 내용 끝부분: {out[-200:]!r}")
            chunk = self._recv(min(left, 0.5))
            if chunk:
                self._buf += chunk
        out, self._buf = self._buf, ""
        return out


class Transport(Protocol):
    def open_channel(self) -> Channel: ...

    def exec(self, command: str, timeout: float) -> str: ...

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
                raise CollectError("SAT 세션이 끊겼습니다")
            time.sleep(0.05)
        return ""

    def close(self) -> None:
        self._chan.close()


class ParamikoTransport:
    """paramiko 기반 실제 접속. 비밀번호는 메모리에만 두고 파일에 쓰지 않는다."""

    def __init__(self, host: str, username: str, password: str, sat_port: int, shell_port: int,
                 host_key: str = "ask", known_hosts: str | None = None, timeout: float = 30.0,
                 confirm: Callable[[str], bool] | None = None) -> None:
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
        import os

        c = self._pm.SSHClient()
        if self.known_hosts and os.path.exists(self.known_hosts):
            c.load_host_keys(self.known_hosts)
        c.set_missing_host_key_policy(self._policy())
        try:
            c.connect(self.host, port=port, username=self.username, password=self._password,
                      timeout=self.timeout, allow_agent=False, look_for_keys=False)
        except self._pm.AuthenticationException as e:
            raise CollectError("로그인 실패 (계정/비밀번호 확인)") from e
        except (OSError, self._pm.SSHException) as e:
            raise CollectError(f"접속 실패 (포트 {port}): {e}") from e
        self._clients[port] = c
        return c

    def open_channel(self) -> Channel:
        chan = self._client(self.sat_port).invoke_shell(term="vt100", width=200, height=1000)
        return _ParamikoChannel(chan)

    def exec(self, command: str, timeout: float) -> str:
        _, out, err = self._client(self.shell_port).exec_command(command, timeout=timeout)
        text = out.read().decode("utf-8", "replace")
        e = err.read().decode("utf-8", "replace")
        return text + (f"\n[stderr]\n{e}" if e.strip() else "")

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

    def close(self) -> None:
        self.closed = True
