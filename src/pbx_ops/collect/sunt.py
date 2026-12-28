"""SSH 5022 위 SAT 세션 (터미널 타입 sunt, 화면 방식).

흐름 (2026-12-10 사내 CM 로그로 확인):
  로그인 → (계정에 따라 "Pin: " → PIN) → "Terminal Type (...): [513]" → sunt → 24행 "Command: " 프롬프트
  명령 입력 → 화면(1~22행) 출력 → 23행 안내
    "press CANCEL to quit --  press NEXT PAGE to continue" → 다음 페이지 키
    명령이 끝나면 24행에 "Command: " 프롬프트를 다시 그림 (23행에 결과 메시지)
  display alarms 등은 결과 전에 조건 입력 화면이 나온다 → 기본값 그대로 제출 키 (2026-12-28 사내 CM 확인)
  display·status 화면이 안내 없이 "Page 1 of 14" 로 멈춰 있으면 마지막 쪽까지 넘기고 취소 키로 나온다 (실장비 미확인)
  명령이 오류로 끝나면 친 글자가 명령줄에 남는다 → 취소 키로 지우고 다음 명령을 보낸다 (2026-12-28 사내 CM)
  명령이 멈추면 취소 키로 "Command: " 프롬프트로 돌아온 뒤 다음 명령을 보낸다
  logoff → "Proceed With Logoff: [n]" → y

다음 페이지/취소 키: 사용자가 쓰는 PuTTY 기본 설정(ESC[n~)의 F7/F1 값 (2026-12-10 사용자 확인).
제출 키: F3 (화면 25행 안내 F3=Submit, 2026-12-28 사용자 확인), 값은 같은 PuTTY 기본 설정의 F3.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from . import safety
from .login import wait_terminal_prompt
from .screen import Screen
from .transport import Channel, CollectError, NoReply, Stopped, readable

TERMINAL_PROMPT = re.compile(r"Terminal Type.*?:\s*\[\w+\]", re.S)
COMMAND_PROMPT = re.compile(r"\x1b\[24;1H\x1b\[KCommand: ")
_GAP = r"(?:\s|\x1b\[[0-9;]*[A-Za-z])+"
# list 명령: "press NEXT PAGE to continue" / display alarms 결과: "... CANCEL to abort or NEXT PAGE for next page"
NEXT_PAGE_MSG = re.compile(_GAP.join(("NEXT", "PAGE", "(?:to", "continue|for", "next", "page)")))
# display alarms 결과의 마지막 쪽: "... complete, or PREV PAGE for previous page" (프롬프트 없이 멈춤)
LAST_PAGE_MSG = re.compile(r"\bcomplete\b", re.I)
NO_LONG = re.compile(r'"long" is an invalid', re.I)
FORM = re.compile(r"options control which \w+ will be displayed", re.I)  # 조건 입력 화면
PAGE_OF = re.compile(r"Page\s+(\d+)\s+of\s+(\d+)", re.I)
LOGOFF_CONFIRM = re.compile(r"Proceed With Logoff")

# PuTTY 기본(ESC[n~) 기능키 값 = 사용자가 실제로 페이지를 넘길 때 쓰는 키
DEFAULT_NEXT_PAGE = "\x1b[18~"  # F7
DEFAULT_CANCEL = "\x1b[11~"     # F1
CLEAR_FIELD = "\x1b[14~"        # F4 (25행 안내의 F4=Clr Fld)
DEFAULT_SUBMIT = "\x1b[13~"     # F3
PAGE_QUIET = 1.5    # 'Page 1 of 14' 화면이 다 그려졌다고 보는 조용한 시간
CLEAR_WAIT = 3.0    # 오류 뒤 명령줄을 지울 때 기다리는 시간
RECOVER_WAIT = 5.0  # 취소 키를 보낸 뒤 프롬프트를 기다리는 시간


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
                 settle: float = 0.3, pin: str = "", submit_key: str = DEFAULT_SUBMIT) -> None:
        self.ch = channel
        self.timeout = timeout
        self.max_pages = max_pages
        self.next_page_key = next_page_key
        self.cancel_key = cancel_key
        self.submit_key = submit_key
        self.settle = settle
        self.received = ""  # 응답이 끊긴 명령에서 받은 원문 (원인 확인용)
        self.stuck = False  # 앞 명령의 화면에서 빠져나오지 못함
        self._pin = pin
        self.screen = Screen()

    def _read(self, done, what: str) -> str:
        try:
            return self.ch.read_until(done, self.timeout)
        except Stopped:
            raise
        except CollectError as e:
            self.received += e.received if isinstance(e, NoReply) else ""
            raise CollectError(f"{what}: {e}") from e

    def _drain(self) -> str:
        """프롬프트 뒤에 바로 이어 오는 화면 지우기 등을 잠깐 더 받아 둔다."""
        return self.ch.drain(self.settle)

    def login(self) -> None:
        pin, self._pin = self._pin, ""
        self.screen.feed(wait_terminal_prompt(self.ch, TERMINAL_PROMPT, self.timeout, pin))
        self.ch.send("sunt\r")
        self.screen.feed(self._read(lambda b: bool(COMMAND_PROMPT.search(b)), "Command 프롬프트 대기"))
        self.screen.feed(self._drain())

    def run(self, command: str) -> SuntResult:
        cmd = safety.check_sat(command)
        if self.stuck:
            self._recover()
        if self.stuck:
            raise CollectError("앞 명령의 화면에서 빠져나오지 못해 실행하지 않음")
        self.received = ""
        try:
            res = self._run(cmd)
            if not res.ok:
                self._clear_line()
                if NO_LONG.search(res.message) and cmd.lower().endswith(" long"):  # long 을 받지 않는 CM
                    res = self._run(cmd[:-len(" long")])
                    if not res.ok:
                        self._clear_line()
            return res
        except Stopped:
            raise
        except CollectError:
            self._recover()
            raise

    def _clear_line(self) -> None:
        """오류가 난 명령의 글자가 다음 명령 앞에 붙지 않게 명령줄을 지운다."""
        self.ch.send(self.cancel_key)
        self._feed_prompt()
        if self.screen.line(24).replace("Command:", "", 1).strip():
            self.ch.send(CLEAR_FIELD)
            self._feed_prompt()

    def _feed_prompt(self) -> None:
        try:
            self.screen.feed(self.ch.read_until(lambda b: bool(COMMAND_PROMPT.search(b)), min(self.timeout, CLEAR_WAIT)))
        except NoReply as e:  # 프롬프트를 다시 그리지 않는 장비
            self.screen.feed(e.received)
        self.screen.feed(self._drain())

    def _recover(self) -> None:
        """취소 키를 보내 명령 프롬프트로 돌아온다. 못 돌아오면 stuck."""
        self.stuck = True
        try:
            self.ch.send(self.cancel_key)
            self.screen.feed(self.ch.read_until(lambda b: bool(COMMAND_PROMPT.search(b)), min(self.timeout, RECOVER_WAIT)))
            self.screen.feed(self._drain())
        except Stopped:
            raise
        except (CollectError, OSError):
            return
        self.stuck = False

    def _run(self, cmd: str) -> SuntResult:
        res = SuntResult(cmd)
        self.received = ""
        before = self.screen.text(1, 22)  # 화면을 새로 그리지 않은 오류 응답 구분용
        self.ch.send(cmd + "\r")
        raw_all = ""
        submitted = False
        page_no = 0  # 'Page n of m' 화면에서 저장한 쪽
        seen, since = 0, time.monotonic()

        def ended(b: str) -> bool:
            return bool(NEXT_PAGE_MSG.search(b) or COMMAND_PROMPT.search(b))

        def is_form(b: str) -> bool:
            return not submitted and bool(FORM.search(readable(b)))

        def is_last(b: str) -> bool:
            return submitted and bool(LAST_PAGE_MSG.search(readable(b)))

        def leave(what: str) -> str:
            """취소 키로 화면에서 나와 프롬프트까지 읽는다."""
            self.ch.send(self.cancel_key)
            rest = self._read(lambda b: bool(COMMAND_PROMPT.search(b)), what) + self._drain()
            self.screen.feed(rest)
            if self.ch.stopped():
                raise Stopped()
            return rest

        def done(b: str) -> bool:
            nonlocal seen, since
            if ended(b) or is_form(b) or is_last(b):
                return True
            if len(b) != seen:
                seen, since = len(b), time.monotonic()
            return bool(b) and time.monotonic() - since >= PAGE_QUIET and bool(page_no or PAGE_OF.search(readable(b)))

        while True:
            seen, since = 0, time.monotonic()
            buf = self._read(done, f"{cmd} {'조건 화면 제출 뒤 ' if submitted else ''}응답 대기")
            buf += self._drain()
            raw_all += buf
            self.received = raw_all
            if not ended(buf) and is_last(buf):
                self.screen.feed(buf)
                res.pages.append(self.screen.text(1, 22))
                raw_all += leave("마지막 쪽 뒤 프롬프트 대기")
                break
            if not ended(buf) and not is_form(buf):  # 안내 없이 멈춘 'Page n of m' 화면
                self.screen.feed(buf)
                m = PAGE_OF.search(self.screen.text(1, 3))
                if not m or int(m[1]) <= page_no:
                    raise CollectError(f"{cmd}: {page_no}쪽 다음으로 넘어가지 않음")
                page_no, last = int(m[1]), int(m[2])
                res.pages.append(self.screen.text(1, 22))
                if page_no < last and not self.ch.stopped():
                    self.ch.send(self.next_page_key)
                    continue
                raw_all += leave("마지막 쪽 뒤 프롬프트 대기")
                break
            if not ended(buf):  # 조건 입력 화면
                rest = self.ch.drain(self.settle * 3)  # 화면을 다 그릴 때까지
                raw_all += rest
                self.screen.feed(buf + rest)
                before = self.screen.text(1, 22)
                submitted = True
                self.ch.send(self.submit_key)
                continue
            prompt = COMMAND_PROMPT.search(buf)
            nxt = NEXT_PAGE_MSG.search(buf)
            if nxt and (not prompt or nxt.start() < prompt.start()):
                self.screen.feed(buf[: nxt.end()])
                page = self.screen.text(1, 22)
                self.screen.feed(buf[nxt.end():])
                same = submitted and bool(res.pages) and page == res.pages[-1]  # 마지막 쪽에서도 같은 안내가 나오는 화면
                if not same:
                    res.pages.append(page)
                if same or len(res.pages) >= self.max_pages or self.ch.stopped():
                    self.ch.send(self.cancel_key)
                    rest = self._read(lambda b: bool(COMMAND_PROMPT.search(b)), "취소 후 프롬프트 대기")
                    raw_all += rest
                    self.screen.feed(rest)
                    if self.ch.stopped():
                        raise Stopped()
                    res.message = "" if same else f"페이지 상한({self.max_pages}) 도달로 중단"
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
            if self.stuck:
                self.ch.send(self.cancel_key)
            self.ch.send("logoff\r")
            self.ch.read_until(lambda b: bool(LOGOFF_CONFIRM.search(b)), min(self.timeout, 5))
            self.ch.send("y\r")
        except (CollectError, OSError):
            pass
        self.ch.close()
