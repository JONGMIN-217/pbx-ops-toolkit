"""SSH 5022 위 SAT 세션 (터미널 타입 sunt, 화면 방식).

흐름 (2026-12-10 사내 CM 로그로 확인):
  로그인 → (계정에 따라 "Pin: " → PIN) → "Terminal Type (...): [513]" → sunt → 24행 "Command: " 프롬프트
  명령 입력 → 화면(1~22행) 출력 → 23행 안내
    "press CANCEL to quit --  press NEXT PAGE to continue" → 다음 페이지 키
    명령이 끝나면 24행에 "Command: " 프롬프트를 다시 그림 (23행에 결과 메시지)
  logoff → "Proceed With Logoff: [n]" → y

다음 페이지/취소 키: 사용자가 쓰는 PuTTY 기본 설정(ESC[n~)의 F7/F1 값 (2026-12-10 사용자 확인).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from . import safety
from .login import wait_terminal_prompt
from .screen import Screen
from .transport import Channel, CollectError

TERMINAL_PROMPT = re.compile(r"Terminal Type.*?:\s*\[\w+\]", re.S)
COMMAND_PROMPT = re.compile(r"\x1b\[24;1H\x1b\[KCommand: ")
NEXT_PAGE_MSG = re.compile(r"press NEXT PAGE to continue")
LOGOFF_CONFIRM = re.compile(r"Proceed With Logoff")

# PuTTY 기본(ESC[n~) 기능키 값 = 사용자가 실제로 페이지를 넘길 때 쓰는 키
DEFAULT_NEXT_PAGE = "\x1b[18~"  # F7
DEFAULT_CANCEL = "\x1b[11~"     # F1


@dataclass
class SuntResult:
    command: str
    pages: list[str] = field(default_factory=list)  # 페이지별 1~22행 텍스트
    message: str = ""                                # 끝났을 때 23행 메시지
    raw: str = ""

    @property
    def ok(self) -> bool:
        m = self.message.lower()
        return "successfully completed" in m or (bool(self.pages) and not m)

    def screen_text(self) -> str:
        """ASA screen capture 와 같은 모양(페이지를 이어 붙인 텍스트) → 분석기 입력."""
        return "\n".join(self.pages) + "\n"


class SuntSession:
    def __init__(self, channel: Channel, timeout: float = 30.0, max_pages: int = 200,
                 next_page_key: str = DEFAULT_NEXT_PAGE, cancel_key: str = DEFAULT_CANCEL,
                 settle: float = 0.3, pin: str = "") -> None:
        self.ch = channel
        self.timeout = timeout
        self.max_pages = max_pages
        self.next_page_key = next_page_key
        self.cancel_key = cancel_key
        self.settle = settle
        self._pin = pin
        self.screen = Screen()

    def _read(self, done, what: str) -> str:
        try:
            return self.ch.read_until(done, self.timeout)
        except CollectError as e:
            raise CollectError(f"{what}: {e}") from e

    def _drain(self) -> str:
        """프롬프트 뒤에 바로 이어 오는 화면 지우기 등을 잠깐 더 받아 둔다."""
        end = time.monotonic() + self.settle
        out = ""
        while time.monotonic() < end:
            chunk = self.ch._recv(0.05)  # noqa: SLF001 - 같은 패키지 내부
            if chunk:
                out += chunk
                end = time.monotonic() + self.settle
        return out

    def login(self) -> None:
        pin, self._pin = self._pin, ""
        self.screen.feed(wait_terminal_prompt(self.ch, TERMINAL_PROMPT, self.timeout, pin))
        self.ch.send("sunt\r")
        self.screen.feed(self._read(lambda b: bool(COMMAND_PROMPT.search(b)), "Command 프롬프트 대기"))
        self.screen.feed(self._drain())

    def run(self, command: str) -> SuntResult:
        cmd = safety.check_sat(command)
        res = SuntResult(cmd)
        before = self.screen.text(1, 22)  # 화면을 새로 그리지 않은 오류 응답 구분용
        self.ch.send(cmd + "\r")
        raw_all = ""
        while True:
            buf = self._read(lambda b: bool(NEXT_PAGE_MSG.search(b) or COMMAND_PROMPT.search(b)), f"{cmd} 응답 대기")
            buf += self._drain()
            raw_all += buf
            prompt = COMMAND_PROMPT.search(buf)
            nxt = NEXT_PAGE_MSG.search(buf)
            if nxt and (not prompt or nxt.start() < prompt.start()):
                self.screen.feed(buf[: nxt.end()])
                res.pages.append(self.screen.text(1, 22))
                self.screen.feed(buf[nxt.end():])
                if len(res.pages) >= self.max_pages:
                    self.ch.send(self.cancel_key)
                    rest = self._read(lambda b: bool(COMMAND_PROMPT.search(b)), "취소 후 프롬프트 대기")
                    raw_all += rest
                    self.screen.feed(rest)
                    res.message = f"페이지 상한({self.max_pages}) 도달로 중단"
                    break
                self.ch.send(self.next_page_key)
                continue
            # 명령 종료: 프롬프트 직전 화면이 마지막 페이지
            self.screen.feed(buf[: prompt.start()])
            res.message = self.screen.line(23).strip()
            page = self.screen.text(1, 22)
            if page.strip() and (res.pages or page != before):
                res.pages.append(page)
            self.screen.feed(buf[prompt.start():])
            break
        res.raw = raw_all
        return res

    def logoff(self) -> None:
        try:
            self.ch.send("logoff\r")
            self.ch.read_until(lambda b: bool(LOGOFF_CONFIRM.search(b)), min(self.timeout, 5))
            self.ch.send("y\r")
        except (CollectError, OSError):
            pass
        self.ch.close()
