"""list configuration software (long) 파서 (사내 CM 실출력, 2026-12-17).

    SOFTWARE VERSION
       Memory Resident: R020x.02.0.229.0
         Disk Resident: R020x.02.0.229.0
    TRANSLATION DATE
       Memory Resident: 10:00 pm  WED DEC 16, 2026
         Disk Resident: 10:00 pm  WED DEC 16, 2026
      Disk Second Copy: good

레코드 1건: version_memory, version_disk, trans_memory, trans_disk, second_copy.
"""

from __future__ import annotations

import re

from ..models import ParseResult

_KV = re.compile(r"^\s*(Memory Resident|Disk Resident|Disk Second Copy):\s*(.*?)\s*$")
_BLOCK = re.compile(r"^\s*(SOFTWARE VERSION|TRANSLATION DATE)\s*$")
_TITLE = re.compile(r"^\s*SOFTWARE VERSIONS\s*$")  # 자동 수집 화면에만 있는 제목 줄


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="list configuration software")
    rec = {"version_memory": "", "version_disk": "", "trans_memory": "", "trans_disk": "", "second_copy": ""}
    block = "SOFTWARE VERSION"  # 제목 줄이 구간 분리에 쓰여 빠질 수 있음
    seen = False
    for line in lines:
        if not line.strip() or _TITLE.match(line):
            continue
        m = _BLOCK.match(line)
        if m:
            block = m.group(1)
            continue
        m = _KV.match(line)
        if not m:
            res.unparsed.append(line)
            continue
        seen = True
        key, val = m.groups()
        if key == "Disk Second Copy":
            rec["second_copy"] = val
            continue
        prefix = "version" if block == "SOFTWARE VERSION" else "trans"
        rec[f"{prefix}_{'memory' if key.startswith('Memory') else 'disk'}"] = " ".join(val.split())
    if seen:
        res.records.append(rec)
    return res
