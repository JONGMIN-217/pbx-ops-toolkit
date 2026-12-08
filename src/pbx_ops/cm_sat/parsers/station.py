"""list station 파서.

레코드는 2줄 1세트다.
  1줄: Ext  Port  Name  Room  Cv1  COR  Cable
  2줄: (Hunt-to)  Type  Surv GK NN  Move  Cv2  COS  TN  Jack
이름(Name)에는 공백이 들어갈 수 있어 헤더의 열 위치로 잘라낸다.
"""

from __future__ import annotations

import re

from ..models import ParseResult

# S00001(IP/SIP 가상 포트), X(하드웨어 미할당), 01A0101(캐비닛 보드), 001V101(G4xx 게이트웨이), T00001
PORT_RE = re.compile(r"^(S\d{5}|X|\d{2}[A-Z]\d{4}|\d{3}V\d{3}|T\d{5})$")
EXT_RE = re.compile(r"^\d{3,13}$")


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="list station")
    port_col, name_col, room_col = 14, 22, 49  # 헤더가 없을 때 쓰는 기본 위치
    current: dict | None = None

    for line in lines:
        if not line.strip():
            continue
        stripped = line.lstrip()
        if stripped.startswith("Ext/"):
            if "Port/" in line:
                port_col = line.index("Port/")
            if "Name/" in line:
                name_col = line.index("Name/")
            if "Room/" in line:
                room_col = line.index("Room/")
            continue
        if stripped.startswith("Hunt-to"):
            continue

        toks = line.split()
        is_first = (
            not line[0].isspace()
            and EXT_RE.match(toks[0]) is not None
            and len(toks) >= 2
            and PORT_RE.match(toks[1]) is not None
        )
        if is_first:
            current = {
                "ext": toks[0],
                "port": toks[1],
                "name": line[name_col:room_col].strip() if len(line) > name_col else "",
                "type": "",
            }
            res.records.append(current)
        elif current is not None and not current["type"]:
            current["type"] = line[port_col:name_col].strip() or toks[0]
        else:
            res.unparsed.append(line)
    return res
