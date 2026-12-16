"""Astra CTI `astramprc.sh` 요약 (사내 테스트 서버 실출력, 2026-12-16).

  server      : master
  address     : 192.0.2.138
  process                              start_time
  ham         :          0
  database    :        710             2026-12-07 07:56:41

값은 프로세스 번호(PID), 0 이면 떠 있지 않음.
어떤 프로세스가 떠야 하는지는 사이트가 CTI 로 쓰는 기능마다 다르다 (사용자 확인 2026-12-16)
→ 사이트 설정의 '0이어도 되는 프로세스' 목록(zero_ok)에 없는 프로세스가 0 이면 확인필요.
"""

from __future__ import annotations

import re

COMMAND = "astramprc.sh"
_HEAD = re.compile(r"^\s*(system|server|id|vip|address)\s*:\s*(.*?)\s*(?:time\s*:\s*(.*))?$")
_PROC = re.compile(r"^\s*([A-Za-z][\w.-]*)\s*:\s*(\d+)\s*(.*)$")


def looks_like(text: str) -> bool:
    return bool(re.search(r"^\s*system\s*:\s*ASTRA\b", text, re.M | re.I)) and "start_time" in text


def parse_zero_ok(value: str | list | None) -> set[str]:
    """'ham, dbproxy' 또는 목록 → 소문자 집합."""
    if not value:
        return set()
    items = value if isinstance(value, (list, tuple, set)) else re.split(r"[,\s]+", value)
    return {i.strip().lower() for i in items if i and i.strip()}


def parse(text: str) -> dict:
    d: dict = {"processes": []}
    in_proc = False
    for line in text.replace("\r", "").splitlines():
        if re.match(r"^\s*process\s+start_time", line):
            in_proc = True
            continue
        if in_proc:
            m = _PROC.match(line)
            if m:
                d["processes"].append({"name": m.group(1), "pid": int(m.group(2)), "start": m.group(3).strip()})
            continue
        m = _HEAD.match(line)
        if m:
            d[m.group(1)] = m.group(2)
            if m.group(3):
                d["time"] = m.group(3).strip()
    return d


def item_summary(text: str, zero_ok: str | set | list | None = None):
    """정기점검 항목 한 줄 (cm_sat.summary.ItemSummary)."""
    from ..cm_sat.summary import CHECK, OK, ItemSummary

    ok = parse_zero_ok(zero_ok)
    d = parse(text)
    procs = d["processes"]
    up = [p["name"] for p in procs if p["pid"]]
    allowed = [p["name"] for p in procs if not p["pid"] and p["name"].lower() in ok]
    down = [p["name"] for p in procs if not p["pid"] and p["name"].lower() not in ok]
    label = f"Astra CTI ({d['server']})" if d.get("server") else "Astra CTI"
    if not procs:
        return ItemSummary(COMMAND, label, CHECK, 0, 0, "프로세스 목록을 읽지 못함 (출력 형식 확인)")
    parts = [f"실행 {len(up)}/{len(procs)}" + (f" ({', '.join(up)})" if up else "")]
    if allowed:
        parts.append(f"사용 안 함(사이트 설정) {len(allowed)}")
    if down:
        hint = "" if ok else " — 사이트 설정에 '0이어도 되는 프로세스'를 넣으면 쓰지 않는 기능은 빠짐"
        return ItemSummary(COMMAND, label, CHECK, len(procs), len(down),
                           ", ".join(parts) + f", 미기동(0) {len(down)}: {', '.join(down)}{hint}")
    return ItemSummary(COMMAND, label, OK, len(procs), 0, ", ".join(parts))
