"""녹취(VTM) 점검서 시트 채우기.

양식 시트(이름에 '녹취' 또는 'VTM')의 Commend(F) 열 글자로 행을 찾는다. Master 열만 있다.
  top -n 1 / free -h / df -h → CTI 시트와 같은 칸 형식 (디스크는 / 만 맨 아래 줄에)
  last -F reboot / ps -ef | grep -i sql / ss -nlpt → 칸은 비워 두고 확인 사항에 한 줄 요약만
    (판정·적는 방식은 사용자 확인 전. 협력업체 시스템이라 사내 실샘플 없음, 가상 샘플로만 시험)
"""

from __future__ import annotations

import re

from ..linux import checks
from ..linux import resources as res
from .cti import resource_updates

VTM_KINDS = ("last", "ss")


def looks_like(text: str) -> bool:
    """녹취 서버 출력: last/ss 명령, 또는 ps … sql 이 들어 있음 (astramprc 가 없는 것)."""
    _, cmds = res.split_commands(text, keep=None)
    return any(k in cmds for k in VTM_KINDS) or ("ps" in cmds and "sql" in text.lower())


def is_sheet(name: str) -> bool:
    return "녹취" in name or "VTM" in name.upper()


_LABEL = {"last": "재기동 이력", "ps": "DB 프로세스", "ss": "서비스 포트"}


def plan(cells: dict[str, str], texts: list[str]) -> tuple[dict, list[str]]:
    """바꿀 칸, 화면용 확인 사항."""
    warnings: list[str] = []
    updates: dict = {}
    if not texts:
        return updates, warnings
    head = next((c for c, v in sorted(cells.items(), key=lambda kv: int(re.sub(r"\D", "", kv[0]) or 0))
                 if v.strip().lower() == "master"), None)
    if head is None:
        warnings.append("[녹취] 'Master' 머리글을 못 찾아 녹취 시트는 건드리지 않음")
        return updates, warnings
    col = re.match(r"[A-Z]+", head).group(0)
    hosts = [res.split_commands(t)[0] for t in texts]
    if len(texts) > 1:
        warnings.append(f"[녹취] 서버 출력이 {len(texts)}개라 첫 번째({hosts[0] or '-'})만 씀")
    text = texts[0]
    rows = sorted({int(c[1:]) for c in cells if c.startswith("F") and c[1:].isdigit()})
    cmd_rows = {r: cells.get(f"F{r}", "") for r in rows}
    updates.update(resource_updates(cells, col, cmd_rows, text, warnings, "녹취"))
    _, cmds = res.split_commands(text, keep=None)
    info = checks.summaries(cmds)
    for r, cmd in cmd_rows.items():
        word = cmd.strip().split()[0].lower() if cmd.strip() else ""
        if word in info:
            warnings.append(f"[녹취] {col}{r} {_LABEL[word]} 칸은 비워 둠 (참고: {info[word]})")
    return updates, warnings


def suggest(cells: dict[str, str], texts: list[str]) -> dict[str, tuple[str | None, list[str], bool]]:
    """승인 화면용: 재기동·DB·포트 칸 → (제안 값, 근거, 사람 판단 필요).

    재기동·포트는 정상 여부를 출력만으로 알 수 없어 값을 고르지 않고 작업자가 판단한다. DB 는 프로세스가 떠 있으면 OK 제안."""
    out: dict[str, tuple[str | None, list[str], bool]] = {}
    if not texts:
        return out
    head = next((c for c, v in cells.items() if v.strip().lower() == "master"), None)
    if head is None:
        return out
    col = re.match(r"[A-Z]+", head).group(0)
    _, cmds = res.split_commands(texts[0], keep=None)
    for c, cmd in cells.items():
        if not c.startswith("F") or not cmd.strip():
            continue
        word = cmd.strip().split()[0].lower()
        coord = f"{col}{c[1:]}"
        if word == "last" and "last" in cmds:
            boots = checks.parse_last_reboot(cmds["last"])
            ev = [f"재기동 {b['start']:%Y-%m-%d %H:%M}" + (" (지금 동작 중)" if b["running"] else "") for b in boots]
            out[coord] = (None, ev or ["재기동 기록 없음(또는 형식 모름)"] + ["비정상 재기동인지 작업자가 판단"], True)
            if boots:
                out[coord][1].append("비정상 재기동인지 작업자가 판단")
        elif word == "ps" and "ps" in cmds:
            procs = checks.parse_ps_grep(cmds["ps"])
            ev = [f"{p['name']} (PID {p['pid']}, {p['user']})" for p in procs] or ["sql 프로세스 없음"]
            out[coord] = ("OK" if procs else None, ev, not procs)
        elif word == "ss" and "ss" in cmds:
            ports = checks.parse_ss_listen(cmds["ss"])
            ev = [f"LISTEN {p['port']} {p['process']}".strip() for p in ports] or ["LISTEN 포트 없음"]
            out[coord] = (None, ev + (["필요한 포트가 모두 열려 있는지 작업자가 판단"] if ports else []), True)
    return out
