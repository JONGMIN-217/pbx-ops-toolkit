"""SSH 위 SAT 세션 (OSSI 터미널 타입)."""

from __future__ import annotations

import re

from . import ossi, safety
from .transport import Channel, CollectError

TERMINAL_PROMPT = re.compile(r"Terminal Type.*?:", re.I | re.S)


def _ends_with_t(buf: str) -> bool:
    lines = buf.replace("\r", "").rstrip("\n").split("\n")
    return bool(lines) and lines[-1].strip() == "t"


class SatSession:
    def __init__(self, channel: Channel, terminal: str = "ossi", timeout: float = 30.0) -> None:
        self.ch = channel
        self.terminal = terminal
        self.timeout = timeout

    def login(self) -> None:
        """터미널 타입 질문에 응답하고 OSSI 준비 상태(t)까지 기다린다."""
        self.ch.read_until(lambda b: bool(TERMINAL_PROMPT.search(b)), self.timeout)
        self.ch.send(self.terminal + "\r")
        self.ch.read_until(_ends_with_t, self.timeout)

    def run(self, command: str) -> tuple[str, ossi.OssiResult]:
        cmd = safety.check_sat(command)  # 설정을 거치지 않은 호출도 한 번 더 검사
        self.ch.send(ossi.build_request(cmd))
        raw = self.ch.read_until(_ends_with_t, self.timeout)
        return raw, ossi.parse_response(raw, cmd)

    def logout(self) -> None:
        try:
            self.ch.send("clogoff\nt\n")
        except (CollectError, OSError):
            pass
        self.ch.close()
