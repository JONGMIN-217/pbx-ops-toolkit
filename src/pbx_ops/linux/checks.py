"""녹취(VTM) 점검서의 리눅스 명령 출력 읽기: `last -F reboot`, `ps -ef | grep -i sql`, `ss -nlpt`.

표준 형식 기준 (util-linux last, procps ps, iproute2 ss). 실샘플 확인 전(가상 샘플만).
  reboot   system boot  3.10.0-1160.el7. Mon Nov  2 03:12:45 2026   still running
  mysql     1402     1  0 Nov02 ?        01:12:09 /usr/sbin/mysqld ...
  LISTEN 0  80  *:3306  *:*  users:(("mysqld",pid=1402,fd=21))
"""

from __future__ import annotations

import re
from datetime import datetime

_REBOOT = re.compile(
    r"^reboot\s+system boot\s+\S+\s+"
    r"(?P<start>\w{3}\s+\w{3}\s+\d+\s+\d\d:\d\d:\d\d\s+\d{4})"
    r"(?:\s+-\s+(?P<end>\w{3}\s+\w{3}\s+\d+\s+\d\d:\d\d:\d\d\s+\d{4})|\s+(?P<still>still running))?")
_SS_HEAD = re.compile(r"^\s*(?:Netid\s+)?State\s+Recv-Q\s+Send-Q\s+Local", re.I)
_SS_PROC = re.compile(r'\(\("([^"]+)"')


def _dt(text: str) -> datetime | None:
    try:
        return datetime.strptime(" ".join(text.split()), "%a %b %d %H:%M:%S %Y")
    except ValueError:
        return None


def parse_last_reboot(text: str) -> list[dict]:
    """[{'start': datetime, 'running': bool}] 최근 것부터 (last 출력 순서 그대로)."""
    rows = []
    for line in text.splitlines():
        m = _REBOOT.match(line.strip())
        if m and (start := _dt(m.group("start"))):
            rows.append({"start": start, "running": bool(m.group("still"))})
    return rows


def parse_ps_grep(text: str) -> list[dict]:
    """`ps -ef | grep ...` 결과에서 grep 자신을 뺀 프로세스 [{'user','pid','cmd','name'}]."""
    rows = []
    for line in text.splitlines():
        parts = line.split(None, 7)
        if len(parts) < 8 or not parts[1].isdigit():
            continue
        cmd = parts[7]
        first = cmd.split()[0]
        if first.rsplit("/", 1)[-1] in ("grep", "egrep"):
            continue
        rows.append({"user": parts[0], "pid": int(parts[1]), "cmd": cmd, "name": first.rsplit("/", 1)[-1]})
    return rows


def parse_ss_listen(text: str) -> list[dict]:
    """`ss -nlpt` 의 LISTEN 줄 [{'port': int, 'address', 'process'}] (포트 순, 같은 포트는 한 번)."""
    rows: dict[int, dict] = {}
    seen_head = False
    for line in text.splitlines():
        if _SS_HEAD.match(line):
            seen_head = True
            continue
        parts = line.split()
        if not seen_head or not parts:
            continue
        if parts[0] == "tcp":  # Netid 열이 있는 형식
            parts = parts[1:]
        if len(parts) < 4 or parts[0] != "LISTEN":
            continue
        local = parts[3]
        addr, _, port = local.rpartition(":")
        if not port.isdigit():
            continue
        m = _SS_PROC.search(line)
        rows.setdefault(int(port), {"port": int(port), "address": addr, "process": m.group(1) if m else ""})
    return [rows[p] for p in sorted(rows)]


def summaries(cmds: dict[str, str]) -> dict[str, str]:
    """재기동·DB·포트 한 줄 요약 (보고서 칸 대신 확인 사항으로 보여 줌)."""
    out = {}
    if "last" in cmds:
        boots = parse_last_reboot(cmds["last"])
        out["last"] = ("최근 재기동 " + ", ".join(b["start"].strftime("%Y-%m-%d %H:%M") for b in boots)
                       if boots else "재기동 기록 없음(또는 형식 모름)")
    if "ps" in cmds:
        procs = parse_ps_grep(cmds["ps"])
        names = sorted({p["name"] for p in procs})
        out["ps"] = f"sql 프로세스 {len(procs)}개 ({', '.join(names)})" if procs else "sql 프로세스 없음"
    if "ss" in cmds:
        ports = parse_ss_listen(cmds["ss"])
        out["ss"] = (f"LISTEN 포트 {len(ports)}개: "
                     + ", ".join(f"{p['port']}({p['process']})" if p["process"] else str(p["port"]) for p in ports)
                     if ports else "LISTEN 포트 없음(또는 형식 모름)")
    return out
