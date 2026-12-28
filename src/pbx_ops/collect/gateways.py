"""CM `list media-gateway` 에서 G450·G430 주소를 찾는다 (2026-12-28 사내 CM 실출력 형식).

  Num Name                 Serial No/     IPV4 Address/     Type    NetRgn   Reg?
                          FW Ver/HW Vint/ IPV6 Address/
                          RecRule         Cntrl IP Addr
  1   GW-1                 00N000000000   192.0.2.20        g450      2       y
                          43 .9  .0  /3
                          none            192.0.2.30

셋째 줄의 Cntrl IP Addr 는 CM 주소라 쓰지 않는다. 이름 칸은 빈칸을 포함할 수 있어 머리글 위치로 자른다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .devices import GATEWAY_LOGIN, Device

COMMAND = "list media-gateway"
_HEAD = re.compile(r"^\s*Num\s+Name\s+Serial No/\s+IPV4 Address/\s+Type\s+NetRgn\s+Reg\?", re.I)
_ROW = re.compile(r"^\s{0,3}(\d+)\s")
_TAIL = re.compile(r"^\s*(\d+\.\d+\.\d+\.\d+)?\s*([A-Za-z]\w*)\s+(\d+)\s+([yn])\b", re.I)
SUPPORTED = ("g450", "g430")


@dataclass
class Gateway:
    num: str
    name: str
    address: str
    type: str
    registered: bool


@dataclass
class GatewayList:
    gateways: list[Gateway] = field(default_factory=list)
    unparsed: list[str] = field(default_factory=list)


def looks_like(text: str) -> bool:
    return any(_HEAD.match(ln) for ln in text.splitlines())


def parse(text: str) -> GatewayList:
    out = GatewayList()
    name_col = serial_col = ip_col = None
    for line in text.replace("\r", "").splitlines():
        if _HEAD.match(line):
            low = line.lower()
            name_col, serial_col, ip_col = low.index("name"), low.index("serial no/"), low.index("ipv4 address/")
            continue
        if ip_col is None or not _ROW.match(line):
            continue
        # FW 줄(43 .9 ...)과 같은 이어지는 줄은 이름 칸 앞이 비어 있어 _ROW 에 걸리지 않는다
        m = _TAIL.match(line[ip_col:])
        if not m:
            out.unparsed.append(line.strip())
            continue
        out.gateways.append(Gateway(_ROW.match(line).group(1), line[name_col:serial_col].strip(),
                                    m.group(1) or "", m.group(2).lower(), m.group(4).lower() == "y"))
    return out


def to_device(g: Gateway, username: str, port: int = 22) -> Device:
    safe = re.sub(r"[^\w-]+", "-", g.name).strip("-")
    return Device(f"mg{g.num}" + (f"-{safe}" if safe else ""), "g450", g.address, username, port, login=GATEWAY_LOGIN)


def item_summary(text: str):
    """정기점검 항목 한 줄: CM 에 등록되지 않은 gateway 가 있으면 확인필요."""
    from ..cm_sat.summary import CHECK, OK, ItemSummary

    got = parse(text)
    down = [f"{g.num} {g.name}".strip() for g in got.gateways if not g.registered]
    parts = [f"게이트웨이 {len(got.gateways)}대, 등록 {len(got.gateways) - len(down)}대"]
    if down:
        parts.append("미등록: " + ", ".join(down))
    if got.unparsed:
        parts.append(f"해석 못 한 줄 {len(got.unparsed)}개")
    issues = len(down) + len(got.unparsed)
    return ItemSummary(COMMAND, "게이트웨이 등록", CHECK if issues else OK, len(got.gateways), issues, ", ".join(parts))
