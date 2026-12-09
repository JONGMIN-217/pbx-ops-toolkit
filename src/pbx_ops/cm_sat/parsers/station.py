"""list station 파서.

레코드는 2줄 1세트다.
  1줄: Ext  [Port]  [Name]  [Room]  Cv1  COR ...
  2줄: [Hunt-to]  Type  ...  Move  ...
실출력 기준 특징 (사내 CM, 2026-12)
- 머리글(Port/, Name/) 위치와 실제 값 위치가 3칸가량 어긋남 → 열 위치 대신 토큰으로 자름
- 포트가 비어 있는 내선이 있음 (virtual, XMOBILE 등)
- 2줄째 맨 앞에 Hunt-to 내선이 올 수 있음 → 1줄/2줄은 순서(짝)로 구분
- 이름은 공백 1칸을 포함할 수 있고, 다음 열과는 2칸 이상 떨어짐
"""

from __future__ import annotations

import re

from ..models import ParseResult

# S00001/S000001(IP·SIP 가상 포트), X(하드웨어 미할당), 01A0101(캐비닛 보드), 001V101(G4xx 게이트웨이), T00001
PORT_RE = re.compile(r"^(S\d{5,6}|X|\d{2}[A-Z]\d{4}|\d{3}V\d{3,4}|T\d{5})$")
LINE1_RE = re.compile(r"^(?P<ext>\d{3,13})\s+(?P<rest>.*)$")
_GAP = re.compile(r"\s{2,}")


def _split_line1(rest: str) -> tuple[str, str]:
    """1줄째 Ext 뒤 부분에서 (포트, 이름)을 뽑는다."""
    rest = rest.strip()
    first = rest.split(" ", 1)[0] if rest else ""
    port = ""
    if PORT_RE.match(first):
        port = first
        rest = rest[len(first):].strip()
    name = _GAP.split(rest, 1)[0] if rest else ""
    # 이름 칸이 비어 있으면 rest 는 Room/COR 숫자로 시작한다 → 이름 아님
    if re.fullmatch(r"\d{1,3}", name) and _GAP.search(rest) is None:
        name = ""
    return port, name


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="list station")
    current: dict | None = None
    expect_second = False

    for line in lines:
        if not line.strip():
            continue
        stripped = line.lstrip()
        if stripped.startswith(("Ext/", "Hunt-to")):
            expect_second = False
            continue

        if expect_second and current is not None:
            toks = line.split()
            if line[0].isspace():
                current["type"] = toks[0]
            else:
                current["hunt_to"] = toks[0]
                current["type"] = toks[1] if len(toks) > 1 else ""
            expect_second = False
            continue

        m = LINE1_RE.match(line)
        if m and not line[0].isspace():
            port, name = _split_line1(m.group("rest"))
            current = {"ext": m.group("ext"), "port": port, "name": name, "type": "", "hunt_to": ""}
            res.records.append(current)
            expect_second = True
        else:
            res.unparsed.append(line)
    return res
