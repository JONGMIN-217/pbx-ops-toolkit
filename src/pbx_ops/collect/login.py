"""SAT(5022) 접속 뒤 터미널 타입 질문까지: 계정에 따라 먼저 나오는 PIN 질문에 답한다.

사내 CM 로그(samples/collect/real/list_station_sunt.log)의 순서:
  Last login … → "Pin: " → System … → "Terminal Type (513, …): [513] "
PIN 을 묻지 않는 계정은 바로 터미널 타입 질문이 나온다. PIN 은 한 번만 보내고 파일·오류 문구에 남기지 않는다.
"""

from __future__ import annotations

import re

from .transport import Channel, CollectError, Stopped

PIN_PROMPT = re.compile(r"^\W*pin\s*:", re.I | re.M)
_ESC = re.compile(r"\x1b(?:\[[0-9;?]*[@-~]|.)")


def _asks_pin(buf: str) -> bool:
    return bool(PIN_PROMPT.search(_ESC.sub("", buf).replace("\r", "\n")))


def wait_terminal_prompt(ch: Channel, terminal: re.Pattern, timeout: float, pin: str = "") -> str:
    """터미널 타입 질문까지 받은 내용. PIN 을 물으면 pin 을 보낸다."""
    try:
        buf = ch.read_until(lambda b: bool(terminal.search(b)) or _asks_pin(b), timeout)
    except Stopped:
        raise
    except CollectError as e:
        raise CollectError(f"터미널 타입 질문 대기: {e}") from e
    if terminal.search(buf):
        return buf
    if not pin:
        raise CollectError("장비가 PIN 을 묻습니다. PIN 칸에 입력한 뒤 다시 시작하세요")
    ch.send(pin + "\r")
    try:
        after = ch.read_until(lambda b: bool(terminal.search(b)) or _asks_pin(b), timeout)
    except Stopped:
        raise
    except CollectError as e:
        raise CollectError("PIN 입력 뒤 응답이 없거나 접속이 끊겼습니다. PIN 을 확인하세요: "
                           + str(e).replace(pin, "****")) from None
    if not terminal.search(after):
        raise CollectError("PIN 이 맞지 않습니다 (장비가 다시 물음). 잠금을 막기 위해 다시 보내지 않았습니다")
    return after
