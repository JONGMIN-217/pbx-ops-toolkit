"""CM `server`·`statapp`·`almdisplay` 판정과 Active/Standby 판별.

사내 이중화 CM 실출력(2026-12-28) 기준. 이중화가 아닌 CM 의 `server` 는 실출력이 없다.
  statapp:  filesyncd   8/ 8 UP STANDBY      TraceLogger   3/ 3 UP
  server:         Standby Busied? no
               Standby Refreshed? yes
               Standby Shadowing: on
                Duplication Link: up
                Mode: Active                   Mode: Standby
     Server Hardware: okay          Server Hardware: okay
"""

from __future__ import annotations

import re

COMMANDS = ("server", "statapp")
_PROC = re.compile(r"^\s*([\w.-]+)\s+(\d+)\s*/\s*(\d+)\s+([A-Z][A-Z ]*?)\s*$")
_PROMPT = re.compile(r"^\[collect@([\w-]+) ~\]\$\s*(\S*)")
_FIELD = r"\b{}\s*[:?]\s*(\S+)"
# 알람 줄: SERVER 는 ID Source EvtID Lvl Ack Date, CommunicaMgr 는 ID MO Source On-Bd Lvl Ack Date (실출력 2026-12-30)
_ALARM = {"SERVER": re.compile(r"\d+\s+\S+\s+\d+\s+([A-Z]{3})\s+[YN]\b"),
          "CommunicaMgr": re.compile(r"\d+\s+\S+\s+\S+\s+[YNyn]\s+([A-Z]{3})\s+[YN]\b")}
_ALARM_HEAD = re.compile(r"ID\s+(Source\s+EvtID|MO\s+Source\s+On Bd)\s+Lvl\s+Ack")
# 두 서버 공통 항목과 정상 값
_PAIR = {"Standby Busied": "no", "Standby Refreshed": "yes", "Standby Shadowing": "on", "Duplication Link": "up"}
# 서버마다 나오는 항목과 정상 값
_EACH = {"Server Hardware": "okay", "Processes": "okay", "Major Alarms": "no", "Processor Ethernet": "up"}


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


def _check_processes(text: str, want: str, parts: list[str], problems: list[str]) -> int:
    procs = processes(text)
    if not procs:
        problems.append("statapp 결과를 읽지 못함")
        return 0
    if "CommunicaMgr" not in [p[0] for p in procs]:
        problems.append("CommunicaMgr 줄이 없음 (출력이 잘렸을 수 있음)")
    off = [p for p in procs if p[3].startswith("OFF")]
    bad = [p for p in procs if p not in off and (p[1] < p[2] or not p[3].startswith("UP"))]
    parts.append(f"프로세스 {len(procs) - len(off) - len(bad)}/{len(procs) - len(off)} UP")
    if off:
        problems.append(f"OFF {len(off)}개: " + ", ".join(p[0] for p in off))
    problems += [f"{n} {a}/{b} {s}" for n, a, b, s in bad]
    now = role(text)
    if now and now != want:
        problems.append(f"{want.capitalize()} 가 아니라 {now.capitalize()} 로 동작 중")
    return len(procs)


def _check_server(text: str, parts: list[str], problems: list[str]) -> int:
    modes = _fields(text, "Mode")
    if not modes:
        problems.append("server 결과를 읽지 못함")
        return 0
    if len(modes) > 1 or _fields(text, "Duplication Link"):
        parts.append("이중화 " + "/".join(x.capitalize() for x in modes))
        if sorted(modes) != ["active", "standby"]:
            problems.append("Active·Standby 한 대씩이 아님")
        checks = {**_PAIR, **_EACH}
    else:
        parts.append(f"단일 서버 {modes[0].capitalize()}")
        if modes != ["active"]:
            problems.append("Active 가 아님")
        checks = _EACH
    for name, good in checks.items():
        got = _fields(text, name)
        if len(got) != (len(modes) if name in _EACH else 1):
            problems.append(f"{name} 을 읽지 못함")
        elif any(v != good for v in got):
            problems.append(f"{name}: {'/'.join(got)}")
    return len(modes)


def _summary(command: str, label: str, count: int, parts: list[str], problems: list[str]):
    from ..cm_sat.summary import CHECK, OK, ItemSummary

    detail = ", ".join(parts)
    if problems:
        detail += (" — 확인: " if detail else "확인: ") + ", ".join(problems)
    return ItemSummary(command, label, CHECK if problems else OK, count, len(problems), detail)


def item_summary(text: str):
    """CM Standby 서버의 `server`·`statapp` 한 줄."""
    m = _PROMPT.search(text)
    parts, problems = [], []
    count = _check_processes(text, "standby", parts, problems)
    _check_server(text, parts, problems)
    return _summary("server/statapp", f"CM Standby ({m[1]})" if m else "CM Standby", count, parts, problems)


def server_item(text: str):
    parts, problems = [], []
    count = _check_server(text, parts, problems)
    return _summary("server", "서버 상태 (CM)", count, parts, problems)


def statapp_item(text: str):
    parts, problems = [], []
    count = _check_processes(text, "active", parts, problems)
    return _summary("statapp", "프로세스 (CM)", count, parts, problems)


def alarm_item(text: str):
    """almdisplay: MAJOR 가 없으면 OK (알람 기준은 display alarms 와 같음)."""
    parts, problems, count, sections = [], [], 0, {}
    current = None
    for line in text.replace("\r", "").splitlines():
        body = line.strip()
        title = re.fullmatch(r"(CommunicaMgr|SERVER) ALARMS", body)
        if title:
            current = sections.setdefault(title[1], [])
        elif not body or set(body) <= {"="} or _ALARM_HEAD.match(body):
            continue
        elif current is not None:
            current.append(body)
    for name in ("CommunicaMgr", "SERVER"):
        if not sections.get(name):
            problems.append(f"{name} 알람을 읽지 못함")
            continue
        lines = [x for x in sections[name] if not re.match(r"No \S+ Alarms", x, re.I)]
        levels = [m[1] if (m := _ALARM[name].match(x)) else "" for x in lines]
        count += len(lines)
        major, unread = levels.count("MAJ"), sum(1 for v in levels if v not in ("MAJ", "MIN", "WRN"))
        parts.append(f"{name} " + (f"MAJOR 외 {len(lines) - major - unread}건 (보고 대상 아님)"
                                   if len(lines) > major + unread else "MAJOR 없음" if not major and not unread else "알람 있음"))
        if major:
            problems.append(f"{name} MAJOR {major}건")
        if unread:
            problems.append(f"{name} 해석 못 한 줄 {unread}개")
    return _summary("almdisplay", "서버 알람 (CM)", count, parts, problems)


ACTIVE_ITEMS = {"shell_server.txt": server_item, "shell_statapp.txt": statapp_item, "shell_almdisplay.txt": alarm_item}
