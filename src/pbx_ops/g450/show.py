"""G450 `show system` 요약 (사내 G450 실출력, 2026-12-14).

  G450-001(super)# show system
  Uptime (d,h:m:s)        : 7,01:16:19
  Model                   : G450
  Mainboard FW Vintage    : 43.9.0
  PSU #1                  : AC 400W
  Media Socket #1         : MP80 VoIP DSP Module
  FAN Tray                : Present

G450 은 ASA 로 뽑을 수 없어 SSH 화면(PuTTY 로그·복사)으로 받는다.
판정: FAN Tray 가 Present 가 아니거나 PSU 값에 fail/fault 가 있으면 확인필요.
가동 시간 1일 미만은 '최근 재기동' 참고로만 표시. 펌웨어 버전은 판정하지 않음
(설치 후 거의 업그레이드 안 함, 사용자 확인 2026-12-09).
"""

from __future__ import annotations

import re

COMMAND = "show system"
_KV = re.compile(r"^\s*([A-Za-z].*?)\s+:\s?(.*)$")  # 키 안에 ':' 가 있어 (d,h:m:s) 앞 공백 + ':' 로 나눔
_PROMPT = re.compile(r"^\s*([\w.-]+)\((?:super|config[\w-]*)?\)#")
_UPTIME = re.compile(r"^\s*(\d+),(\d+):(\d+):(\d+)")
_BAD = re.compile(r"fail|fault|error|not ok", re.I)


def looks_like_show_system(text: str) -> bool:
    return "Mainboard FW Vintage" in text and re.search(r"^\s*Model\s*:\s*G4\d0", text, re.M) is not None


def parse_show_system(text: str) -> dict:
    """{키: 값} + host(프롬프트의 장비 이름). 키는 화면 글자 그대로 (예: 'PSU #1')."""
    out: dict[str, str] = {}
    for line in text.replace("\r", "").splitlines():
        m = _PROMPT.match(line)
        if m:
            out.setdefault("host", m.group(1))
            continue
        m = _KV.match(line)
        if m:
            out[m.group(1).strip()] = m.group(2).strip()
    return out


def uptime_days(value: str) -> float | None:
    m = _UPTIME.match(value or "")
    if not m:
        return None
    d, h, mi, s = (int(x) for x in m.groups())
    return d + (h * 3600 + mi * 60 + s) / 86400


def item_summary(text: str):
    """정기점검 항목 한 줄 (cm_sat.summary.ItemSummary)."""
    from ..cm_sat.summary import CHECK, OK, ItemSummary

    info = parse_show_system(text)
    host = info.get("host", "")
    model = info.get("Model", "G450")
    label = f"{model} 장비 ({host})" if host else f"{model} 장비"
    problems = []
    fan = info.get("FAN Tray")
    if fan is not None and fan.lower() != "present":
        problems.append(f"FAN Tray {fan}")
    psus = {k: v for k, v in info.items() if k.startswith("PSU")}
    for k, v in psus.items():
        if _BAD.search(v):
            problems.append(f"{k} {v}")
    present_psu = [v for v in psus.values() if v and "not present" not in v.lower()]
    sockets = [v for k, v in info.items() if k.startswith("Media Socket") and v and "not present" not in v.lower()]
    parts = [f"{model} FW {info.get('Mainboard FW Vintage', '?')}"]
    days = uptime_days(info.get("Uptime (d,h:m:s)", ""))
    if days is not None:
        parts.append("가동 1일 미만 (최근 재기동, 참고)" if days < 1 else f"가동 {int(days)}일")
    parts.append(f"PSU {len(present_psu)}개")
    if sockets:
        parts.append(", ".join(s.replace(" VoIP DSP Module", "") for s in sockets))
    if fan is not None and not problems:
        parts.append("FAN 정상")
    detail = ", ".join(parts)
    if problems:
        return ItemSummary(COMMAND, label, CHECK, 1, len(problems), detail + " — " + ", ".join(problems))
    return ItemSummary(COMMAND, label, OK, 1, 0, detail)
