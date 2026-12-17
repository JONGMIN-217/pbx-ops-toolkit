"""display capacity 파서 (사내 CM 실출력, 2026-12-17, 여러 페이지).

                 TOTAL LICENSED CAPACITY                              License
                                                      Used Available  Limit
                                  Station Capacity:      22     236      258
        CONCURRENT USAGE COUNTS
                                IP Stations:         5      17995     18000

레코드 = '이름: 사용 가용 한도' 한 줄. section 은 바로 위 대문자 제목(TOTAL LICENSED CAPACITY 등).
값이 '-' 이거나 없으면 None. 한도 뒤 '+'·'*' 표시는 뗀다.
CURRENT SYSTEM INFORMATION 의 Software Load 등은 meta 에 둔다.
"""

from __future__ import annotations

import re

from ..models import ParseResult

_ROW = re.compile(r"^\s*([^:]*[A-Za-z)][^:]*?):\s+((?:[-\d]+[*+]?\s*){1,3})$")
_INFO = re.compile(r"^\s*(Software Load|Memory Configuration|Offer Category|Platform):\s*(\S.*?)\s*$")
# 제목 뒤에 '-----' 또는 열 머리글(License / System / Used Available Limit)이 같은 줄에 붙기도 한다
_SECTION = re.compile(r"^\s*([A-Z][A-Z0-9 /().,'-]*[A-Z)])(?:\s+-{5,}|\s{3,}(?:License|System|Used\s+Available\s+Limit))?\s*$")
_SKIP_SECTIONS = {"SYSTEM CAPACITY"}


def _num(tok: str) -> int | None:
    tok = tok.rstrip("*+")
    return int(tok) if tok.isdigit() else None


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="display capacity")
    section = ""
    info_block = ""
    for line in lines:
        if not line.strip():
            continue
        m = _INFO.match(line)
        if m and info_block:
            key = m.group(1).lower().replace(" ", "_")
            prefix = "last_" if info_block.startswith("LAST") else ""
            res.meta.setdefault(prefix + key, m.group(2))
            continue
        m = _SECTION.match(line)
        if m and ":" not in line:
            title = m.group(1).strip()
            if title not in _SKIP_SECTIONS:
                section = title
                info_block = title if title.endswith("INFORMATION") else ""
            continue
        m = _ROW.match(line)
        if m:
            vals = [_num(t) for t in m.group(2).split()] + [None, None, None]
            res.records.append({"section": section, "name": " ".join(m.group(1).split()),
                                "used": vals[0], "available": vals[1], "limit": vals[2]})
        # 열 머리글(Used Available Limit)·제품 ID 표 등은 판정에 쓰지 않으므로 넘긴다
    return res


def find(records: list[dict], name: str, section: str | None = None) -> dict | None:
    """이름(대소문자 무시)으로 한 줄 찾기. section 을 주면 그 제목 아래에서만."""
    for r in records:
        if r["name"].lower() == name.lower() and (section is None or r["section"] == section):
            return r
    return None
