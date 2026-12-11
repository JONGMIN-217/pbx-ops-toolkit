"""status trunk <그룹> 파서.

  Member   Port     Service State       Mtce Connected Ports
  0001/001 001V101  in-service/idle     no   S00002
  0080/0001 T000366 in-service/idle    no          (사내 CM 실출력, 2026-12-11)
2페이지부터는 'TRUNK GROUP STATUS' 제목이 다시 나온다.
"""

from __future__ import annotations

import re

from ..models import ParseResult

MEMBER_RE = re.compile(r"^\d{1,4}/\d{1,4}$")  # 실출력: 0080/0001 (멤버 4자리)


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="status trunk")
    for line in lines:
        toks = line.split()
        if not toks or toks[0] in ("Member",) or line.strip() in ("Busy", "TRUNK GROUP STATUS"):
            continue
        if MEMBER_RE.match(toks[0]) and len(toks) >= 3:
            group, member = toks[0].split("/")
            res.records.append(
                {
                    "member": toks[0],
                    "group": str(int(group)),
                    "port": toks[1],
                    "state": toks[2],
                    "mtce_busy": toks[3] if len(toks) > 3 else "",
                    "connected": " ".join(toks[4:]),
                }
            )
        else:
            res.unparsed.append(line)
    return res
