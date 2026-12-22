"""CTI(Astra) 점검서 시트 채우기.

양식 시트(이름에 'CTI' 가 들어간 시트)의 Commend(F) 열 글자로 행을 찾는다.
  top -n 1           → CPU   ' IDLE  :  91.7 %, BUSY :  8.3 %'
  free -h            → 메모리 ' TOTAL :  3.6 G, USED :  1.5 G'
  df -h              → 디스크 ' /     :  9 % ( 33 / 388 G)'  (/ 만 디스크 칸 맨 아래 줄에. 위 /data·/log 칸은 양식 그대로)
  astractl.sh status X → 프로세스 X 정상 체크 (astramprc.sh 의 PID 로 판정)
  vipctl.sh            → HA: Master 는 Active 체크 + [ IP ], Slave 는 Standby 체크

사용자 기준 (2026-12-21): Master 열에만 값·IP 를 넣고, Slave 열은 체크만 한다.
디스크는 모든 솔루션 보고서에 / 용량만 적는다.
체크박스는 양식의 Wingdings 글자(¨ 빈칸)를 þ(체크)로 바꾼다. 칸의 글꼴 run 은 그대로 둔다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..astra import mprc
from ..linux import resources as res
from .xlsx import Rich

EMPTY_BOX, CHECKED_BOX = "¨", "þ"  # Wingdings: 빈 네모 / 체크된 네모
_STATUS = re.compile(r"astractl\.sh\s+status\s+(\w+)", re.I)


@dataclass
class CtiInput:
    """한 CTI 서버의 출력 (astramprc.sh 와 top/free/df 가 같은 파일이든 따로든)."""

    role: str = ""  # master | slave | ''
    host: str = ""
    address: str = ""
    processes: list = field(default_factory=list)
    resource_text: str = ""


def collect_inputs(texts: list[str]) -> list[CtiInput]:
    """astramprc 출력과 top/free/df 출력을 호스트(프롬프트)로 짝지어 서버별로 묶는다."""
    servers: dict[str, CtiInput] = {}
    loose_res: list[tuple[str, str]] = []
    for t in texts:
        host = res.split_commands(t)[0]
        if mprc.looks_like(t):
            d = mprc.parse(t)
            key = host or f"#{len(servers)}"
            s = servers.setdefault(key, CtiInput(host=host))
            s.role = (d.get("server") or "").strip().lower()
            s.address = (d.get("vip") or "").strip() or (d.get("address") or "").strip()
            s.processes = d["processes"]
        if res.looks_like(t):
            loose_res.append((host, t))
    for host, t in loose_res:
        if host and host in servers:
            servers[host].resource_text = t
        elif len(servers) == 1 and not next(iter(servers.values())).resource_text:
            next(iter(servers.values())).resource_text = t
        else:
            servers.setdefault(host or f"res#{len(servers)}", CtiInput(host=host, resource_text=t))
    return list(servers.values())


def _gib(size: str) -> str:
    b = res.to_bytes(size)
    if b is None:
        return size
    g = b / 1024 ** 3
    return f"{g:.0f}" if g >= 10 else f"{g:.1f}".rstrip("0").rstrip(".")


def _checked(si_xml: str, word: str) -> str | None:
    """'¨ 정상 ¨ 장애:' 같은 서식 글자에서 word 바로 앞의 빈 네모를 체크로. 못 찾으면 None."""
    runs = list(re.finditer(r"<r>.*?</r>", si_xml, re.S))
    box_idx = None
    for i, r in enumerate(runs):
        text = "".join(re.findall(r"<t[^>]*>(.*?)</t>", r.group(0), re.S))
        if EMPTY_BOX in text and "Wingdings" in r.group(0):
            box_idx = i
        elif word in text and box_idx is not None:
            r0 = runs[box_idx]
            new = r0.group(0).replace(EMPTY_BOX, CHECKED_BOX, 1)
            return si_xml[:r0.start()] + new + si_xml[r0.end():]
    return None


def _with_ip(si_xml: str, ip: str) -> str:
    """'[              ]' 안에 IP. 괄호 폭은 되도록 유지."""
    def rep(m):
        inner = m.group(1)
        text = f" {ip} "
        return "[" + (text.ljust(len(inner)) if len(text) <= len(inner) else text) + "]"
    return re.sub(r"\[(\s*)\]", rep, si_xml, count=1)


def _free(cells: dict[str, str], coord: str) -> bool:
    return not re.search(r"\d", cells.get(coord, ""))  # 숫자가 아직 없는 틀 그대로인 칸


def resource_updates(cells: dict[str, str], col: str, cmd_rows: dict[int, str], text: str,
                     warnings: list[str], tag: str) -> dict[str, str]:
    """top/free/df 출력으로 CPU·메모리·디스크 칸 (CTI·녹취 시트 공통).

    디스크는 / 용량만, 디스크 칸 맨 아래 줄에 적는다 (위 /data·/log 칸은 양식 그대로, 사용자 12-21).
    """
    _, cmds = res.split_commands(text)
    cpu = res.parse_top(cmds.get("top", ""))
    mem = res.parse_free(cmds.get("free", ""))
    disks = res.parse_df(cmds.get("df", ""))
    out: dict[str, str] = {}
    for r, cmd in cmd_rows.items():
        low = cmd.strip().lower()
        cell = f"{col}{r}"
        if low.startswith("top") and cpu and _free(cells, cell):
            out[cell] = f" IDLE  :  {cpu['idle']:g} %, BUSY :  {cpu['busy']:g} %"
        elif low.startswith("free") and mem and _free(cells, cell):
            out[cell] = f" TOTAL :  {_gib(mem['total'])} G, USED :  {_gib(mem['used'])} G"
        elif low.startswith("df") and disks:
            root = next((d for d in disks if d["mount"] == "/"), None)
            if root is None:
                warnings.append(f"[{tag}] df 출력에 / 가 없어 {cell} 비워 둠")
                continue
            last = r
            while (f"{col}{last + 1}" in cells and "% (" in cells[f"{col}{last + 1}"]
                   and not cmd_rows.get(last + 1, "").strip()):
                last += 1
            c = f"{col}{last}"
            if _free(cells, c):
                out[c] = f" {'/':<5} :  {root['use']} % ( {_gib(root['used'])} / {_gib(root['size'])} G)"
    return out


def plan(cells: dict[str, str], rich: dict[str, str], inputs: list[CtiInput],
         zero_ok=None) -> tuple[dict, list[str]]:
    """바꿀 칸, 화면용 확인 사항. rich: 칸 → 원래 서식 XML(shared string), 없으면 서식 없는 칸."""
    warnings: list[str] = []
    updates: dict = {}
    if not inputs:
        return updates, warnings
    head = next((c for c, v in cells.items() if v.strip().lower() == "master"), None)
    if head is None:
        warnings.append("[cti] 'Master' 머리글을 못 찾아 CTI 시트는 건드리지 않음")
        return updates, warnings
    mcol = re.match(r"[A-Z]+", head).group(0)
    hrow = int(head[len(mcol):])
    scol = next((re.match(r"[A-Z]+", c).group(0) for c, v in cells.items()
                 if v.strip().lower() == "slave" and c.endswith(str(hrow))), None)
    masters = [i for i in inputs if i.role == "master"] or [i for i in inputs if i.role != "slave"]
    master = masters[0] if masters else None
    if len(masters) > 1:
        warnings.append(f"[cti] Master 가 여러 대로 보여 첫 번째({master.host or '-'})만 씀")
    if master is None:
        warnings.append("[cti] Master 서버 출력이 없어 CTI 시트는 건드리지 않음 (astramprc.sh 의 server 값 확인)")
        return updates, warnings
    ok = mprc.parse_zero_ok(zero_ok)

    def check(coord: str, word: str) -> None:
        src = rich.get(coord)
        new = _checked(src, word) if src else None
        if new is None:
            warnings.append(f"[cti] {coord} '{word}' 체크칸을 못 찾음")
        else:
            updates[coord] = Rich(new)

    rows = sorted({int(c[1:]) for c in cells if c.startswith("F") and c[1:].isdigit()})
    cmd_rows = {r: cells.get(f"F{r}", "") for r in rows}
    if master.resource_text:
        updates.update(resource_updates(cells, mcol, cmd_rows, master.resource_text, warnings, "cti"))
    else:
        warnings.append("[cti] Master 의 top/free/df 출력이 없어 CPU·메모리·디스크 칸은 비워 둠")

    for r, cmd in cmd_rows.items():
        m_cell = f"{mcol}{r}"
        if (m := _STATUS.search(cmd)):
            name = m.group(1).lower()
            proc = next((p for p in master.processes if p["name"].lower() == name), None)
            if proc is None:
                warnings.append(f"[cti] astramprc.sh 에 {name} 이 없어 {mcol}{r} 비워 둠")
            elif proc["pid"]:
                check(m_cell, "정상")
                if scol:
                    check(f"{scol}{r}", "정상")
            elif name in ok:
                warnings.append(f"[cti] {name} 은 사이트에서 쓰지 않는 프로세스(0)라 {mcol}{r} 비워 둠")
            else:
                warnings.append(f"[cti] Master {name} 미기동(PID 0): {mcol}{r} 비워 둠, 현장 확인")
        elif "vipctl" in cmd.lower():
            check(m_cell, "Active")
            if master.address and m_cell in updates:
                updates[m_cell] = Rich(_with_ip(updates[m_cell], master.address))
            elif not master.address:
                warnings.append("[cti] astramprc.sh 에 vip·address 가 없어 Active [ ] 의 IP 는 비워 둠")
            if scol:
                stand = f"{scol}{r + 1}"
                if "Standby" in cells.get(stand, ""):
                    check(stand, "Standby")
    return updates, warnings
