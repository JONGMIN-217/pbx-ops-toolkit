"""CM 이중화 Standby 서버의 `server`·`statapp` 요약과 Active/Standby 판별.

형식은 Avaya 공개 문서와 게시글의 출력 기준이다 (사내 이중화 CM 실샘플 확인 전).
  statapp:  TraceLogger   0/ 3 DOWN        filesyncd   8/ 8 UP STANDBY
  server:   Mode: Active                   Mode: Standby
            Server Hardware: okay          Server Hardware: okay
            Processes: okay                Processes: okay
            Duplication Link: up
"""

from __future__ import annotations

import re

COMMANDS = ("server", "statapp")
_PROC = re.compile(r"^\s*([\w.-]+)\s+(\d+)\s*/\s*(\d+)\s+([A-Z][A-Z ]*?)\s*$")
_PROMPT = re.compile(r"^\[collect@([\w-]+) ~\]\$\s*(\S*)")
_FIELD = r"{}\s*:\s*(\S+)"


def processes(text: str) -> list[tuple[str, int, int, str]]:
    """statapp 줄: (이름, 떠 있는 수, 전체 수, 상태)."""
    found = (_PROC.match(line) for line in text.replace("\r", "").splitlines())
    return [(m[1], int(m[2]), int(m[3]), m[4]) for m in found if m]


def role(statapp: str) -> str:
    """이 서버의 역할: 'standby' | 'active' | '' (알 수 없음). 떠 있는 프로세스의 상태 글자로 정한다."""
    up = [state for _, _, _, state in processes(statapp) if state.startswith("UP")]
    if not up:
        return ""
    return "standby" if sum("STANDBY" in s for s in up) * 2 > len(up) else "active"


def _fields(text: str, name: str) -> list[str]:
    return [v.lower() for v in re.findall(_FIELD.format(re.escape(name)), text, re.I)]


def looks_like(text: str) -> bool:
    return bool(processes(text) or _fields(text, "Mode"))


def item_summary(text: str):
    from ..cm_sat.summary import CHECK, OK, ItemSummary

    m = _PROMPT.search(text)
    label = f"CM Standby ({m[1]})" if m else "CM Standby"
    parts, problems = [], []
    procs = processes(text)
    if procs:
        off = [p for p in procs if p[3].startswith("OFF")]
        bad = [p for p in procs if p not in off and (p[1] < p[2] or not p[3].startswith("UP"))]
        parts.append(f"프로세스 {len(procs) - len(off) - len(bad)}/{len(procs) - len(off)} UP")
        if off:
            parts.append(f"OFF {len(off)}개 (참고)")
        problems += [f"{n} {a}/{b} {s}" for n, a, b, s in bad]
        if role(text) == "active":
            problems.append("Standby 가 아니라 Active 로 동작 중")
    else:
        problems.append("statapp 결과를 읽지 못함")
    modes = _fields(text, "Mode")
    if modes:
        parts.append("이중화 " + "/".join(x.capitalize() for x in modes))
        if sorted(modes) != ["active", "standby"]:
            problems.append("Active·Standby 한 대씩이 아님")
        for name in ("Server Hardware", "Processes"):
            if any(v != "okay" for v in _fields(text, name)):
                problems.append(f"{name} 이상")
        if any(v != "up" for v in _fields(text, "Duplication Link")):
            problems.append("Duplication Link 이상")
        if "no" in _fields(text, "Standby Refreshed"):
            problems.append("Standby Refreshed: no")
    else:
        problems.append("server 결과를 읽지 못함")
    detail = ", ".join(parts)
    if problems:
        detail += (" — 확인: " if detail else "확인: ") + ", ".join(problems)
    return ItemSummary("server/statapp", label, CHECK if problems else OK, len(procs), len(problems), detail)
