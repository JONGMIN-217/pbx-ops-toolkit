"""SAT sunt 터미널 화면 해석기 (제어 문자 → 80x25 텍스트 화면).

2026-12-10 사내 CM(SSH 5022, sunt) 로그에서 확인한 시퀀스만 다룬다.
- 커서 이동 ESC[r;cH (열 0 은 1로 취급), ESC[A/B/C/D
- 지우기 ESC[K, ESC[J / ESC[0J / ESC[2J, ESC c (초기화)
- 커서 저장·복원 ESC 7 / ESC 8
- 무시: 색상 ESC[..m, 스크롤 영역 ESC[..r, ESC[?..h/l, sunt 전용 ESC[..| / ESC[..z, ESC< 등 2바이트 시퀀스
"""

from __future__ import annotations

import re

_CSI = re.compile(r"\x1b\[([?]?)([0-9;]*)([@-~])")


class Screen:
    def __init__(self, rows: int = 25, cols: int = 80) -> None:
        self.rows, self.cols = rows, cols
        self.reset()

    def reset(self) -> None:
        self.buf = [[" "] * self.cols for _ in range(self.rows)]
        self.r = self.c = 0
        self._saved = (0, 0)

    # ------------------------------------------------------------ 출력
    def _put(self, ch: str) -> None:
        if self.c >= self.cols:
            return  # 줄 끝에서는 넘기지 않고 버림 (SAT 는 위치 지정으로 그림)
        self.buf[self.r][self.c] = ch
        self.c += 1

    def _clear_row(self, r: int, start: int = 0) -> None:
        for i in range(start, self.cols):
            self.buf[r][i] = " "

    def _csi(self, private: str, params: str, final: str) -> None:
        nums = [int(p) if p else 0 for p in params.split(";")] if params else []
        n = (nums[0] if nums else 0) or 1
        if private:
            return
        if final in "Hf":
            row = (nums[0] if nums else 1) or 1
            col = (nums[1] if len(nums) > 1 else 1) or 1
            self.r = min(max(row, 1), self.rows) - 1
            self.c = min(max(col, 1), self.cols) - 1
        elif final == "A":
            self.r = max(self.r - n, 0)
        elif final == "B":
            self.r = min(self.r + n, self.rows - 1)
        elif final == "C":
            self.c = min(self.c + n, self.cols - 1)
        elif final == "D":
            self.c = max(self.c - n, 0)
        elif final == "K":
            mode = nums[0] if nums else 0
            if mode == 0:
                self._clear_row(self.r, self.c)
            elif mode == 2:
                self._clear_row(self.r)
        elif final == "J":
            mode = nums[0] if nums else 0
            if mode == 2:
                for r in range(self.rows):
                    self._clear_row(r)
            elif mode == 0:
                self._clear_row(self.r, self.c)
                for r in range(self.r + 1, self.rows):
                    self._clear_row(r)
        # m, r, |, z 등은 화면 내용에 영향 없음 → 무시

    def feed(self, data: str) -> None:
        i, n = 0, len(data)
        while i < n:
            ch = data[i]
            if ch == "\x1b":
                m = _CSI.match(data, i)
                if m:
                    self._csi(m.group(1), m.group(2), m.group(3))
                    i = m.end()
                    continue
                nxt = data[i + 1] if i + 1 < n else ""
                if nxt == "c":
                    self.reset()
                elif nxt == "7":
                    self._saved = (self.r, self.c)
                elif nxt == "8":
                    self.r, self.c = self._saved
                i += 2  # 그 밖의 2바이트 시퀀스(ESC<, ESC S 등)는 무시
                continue
            if ch == "\r":
                self.c = 0
            elif ch == "\n":
                self.r = min(self.r + 1, self.rows - 1)
            elif ch == "\t":
                self.c = min((self.c // 8 + 1) * 8, self.cols)
            elif ch == "\b":
                self.c = max(self.c - 1, 0)
            elif ch >= " ":
                self._put(ch)
            i += 1

    # ------------------------------------------------------------ 읽기
    def line(self, row: int) -> str:
        """row 는 1부터."""
        return "".join(self.buf[row - 1]).rstrip()

    def text(self, first: int = 1, last: int | None = None) -> str:
        last = last or self.rows
        return "\n".join(self.line(r) for r in range(first, last + 1))


# ---------------------------------------------------------------- 저장된 터미널 로그(PuTTY 등) 재생
_PROMPT = re.compile(r"\x1b\[24;1H\x1b\[KCommand: ")
_NEXT_PAGE = re.compile(r"press NEXT PAGE to continue")


def is_terminal_log(text: str) -> bool:
    """제어 문자(ESC[...)가 섞인 원시 터미널 로그인지."""
    return "\x1b[" in text


def log_screens(text: str, rows: int = 25, cols: int = 80) -> list[str]:
    """PuTTY "All session output" 로그를 화면에 다시 그려, 명령 결과 화면(1~22행)을 차례로 돌려준다.

    sunt 세션 규칙(sunt.py 와 같음): 다음 페이지 안내가 나오면 그 페이지, 'Command:' 프롬프트를 다시 그리기
    직전 화면이 명령 결과의 마지막 페이지.
    """
    scr = Screen(rows, cols)
    out: list[str] = []
    pos = 0
    marks = sorted([(m.start(), "prompt") for m in _PROMPT.finditer(text)] +
                   [(m.end(), "page") for m in _NEXT_PAGE.finditer(text)])
    for at, _kind in marks:
        scr.feed(text[pos:at])
        pos = at
        page = scr.text(1, 22)
        if page.strip() and (not out or out[-1] != page):
            out.append(page)
    scr.feed(text[pos:])
    last = scr.text(1, 22)
    if last.strip() and (not out or out[-1] != last):
        out.append(last)
    return out
