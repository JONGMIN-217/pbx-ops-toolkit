"""프롬프트가 있는 대화형 SSH 세션 (G450 CLI, 리눅스 셸).

PuTTY 로 접속해 명령을 치는 것과 같은 방식이라, 받은 글자가 기존에 받은 실샘플과 같은 모양이다.
G450 은 명령 한 번 실행(exec) 방식을 쓸 수 없고, 리눅스도 로그인 셸이어야 statapp·astramprc.sh 의 경로가 잡힌다.
페이지 안내 문구("... space ... continue", "--More--")는 실장비 로그로 확인하지 못했다.
"""

from __future__ import annotations

import re

from . import devices
from .transport import Channel, CollectError, Stopped

SETTLE = 0.5  # 로그인 배너가 다 나왔는지 기다리는 시간 (초)
PAGER = re.compile(r"[^\r\n\x08\x1b]*(?:\bspace\b[^\r\n\x08\x1b]*\bcontinue\b|--\s*more\s*--)[^\r\n\x08\x1b]*", re.I)
PROMPT = re.compile(r"^(?:\S.{0,78})?[$#>]\s*$")
_ESC = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[()][0-9A-Za-z]|\x1b[=>78cM]")
_NOT_FOUND = re.compile(r"command not found|: not found\s*$|No such file or directory", re.I | re.M)


def _overwrite(line: str) -> str:
    """줄 안의 되돌림(\\r)·지움(\\b)을 화면에 보이는 대로."""
    buf: list[str] = []
    pos = 0
    for ch in line:
        if ch == "\r":
            pos = 0
        elif ch == "\b":
            pos = max(pos - 1, 0)
        elif ch >= " " or ch == "\t":
            buf[pos:pos + 1] = [ch]
            pos += 1
    return "".join(buf).rstrip()


def clean(raw: str) -> str:
    text = _ESC.sub("", raw)
    return "\n".join(_overwrite(ln) for ln in PAGER.sub("", text).replace("\r\n", "\n").split("\n"))


def _last_line(raw: str) -> str:
    return _overwrite(_ESC.sub("", raw).replace("\r\n", "\n").rsplit("\n", 1)[-1]).strip()


class ShellSession:
    def __init__(self, channel: Channel, timeout: float = 30.0, settle: float | None = None, max_pages: int = 200) -> None:
        self.ch = channel
        self.timeout, self.max_pages = timeout, max_pages
        self.settle = SETTLE if settle is None else settle
        self.prompt = ""

    def login(self) -> None:
        """첫 프롬프트를 찾는다. 배너의 '####' 같은 줄에 속지 않게, 조용해진 뒤의 마지막 줄만 본다."""
        buf = ""
        while True:
            try:
                buf += self.ch.read_until(lambda b: bool(PROMPT.match(_last_line(buf + b))), self.timeout)
            except Stopped:
                raise
            except CollectError as e:
                raise CollectError(f"로그인 뒤 명령 입력 줄(프롬프트)을 찾지 못함: {e}") from e
            buf += self.ch.drain(self.settle)
            if PROMPT.match(_last_line(buf)):
                self.prompt = _last_line(buf)
                return

    def run(self, command: str) -> str:
        """명령 하나를 실행해 입력 줄과 끝 프롬프트를 뺀 결과를 돌려준다."""
        if command not in devices.ALLOWED:
            raise CollectError(f"허용 목록에 없는 명령: {command}")
        self.ch.send(command + "\r")
        raw, pages = "", 0

        def finished(b: str) -> bool:
            return "\n" in b and _last_line(b) == self.prompt

        while True:
            chunk = self.ch.read_until(lambda b: finished(raw + b) or bool(PAGER.search(_last_line(b))), self.timeout)
            raw += chunk
            if finished(raw):
                break
            pages += 1
            if pages > self.max_pages:
                raise CollectError(f"페이지 상한({self.max_pages}) 도달로 중단")
            raw += "\r"  # 안내 문구 자리에 다음 내용이 덮어 써짐
            self.ch.send(" ")
        # 채널은 바이트를 그대로 넘긴다 → 리눅스 출력의 한글 복원
        text = clean(raw.encode("latin-1", "replace").decode("utf-8", "replace"))
        return "\n".join(text.split("\n")[1:-1]).strip("\n")


def failed(output: str) -> str:
    """명령이 장비에 없을 때의 메시지 (없으면 빈칸)."""
    head = "\n".join(output.splitlines()[:3])
    return next((ln.strip() for ln in head.splitlines() if _NOT_FOUND.search(ln)), "")


def screen_text(device: devices.Device, outputs: list[tuple[str, str]]) -> str:
    """해석기가 읽는 '프롬프트 + 명령 + 결과' 모양으로 이어 붙인다.

    호스트 이름 자리에는 사이트 설정의 장비 이름을 넣는다 (호스트 이름이 같은 장비가 섞이지 않게)."""
    prompt = f"[collect@{device.name} ~]$" if device.profile.linux else f"{device.name}(super)#"
    return "".join(f"{prompt} {cmd}\n{out}\n" for cmd, out in outputs) + prompt + "\n"
