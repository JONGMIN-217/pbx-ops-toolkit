"""list trunk-group 파서 (사내 CM 실출력, 2026-12-14).

  Grp                                                No.                   Out Que
  No.  TAC  Group Type   Group Name                  Mem  TN  COR CDR Meas Dsp Len
  1    5001 sip          sip trunk                   30   1   1   y   none n   0
  2    5002 co           00-0000-0000(Corp.Fax KT)   1    1   1   y   none n   0
그룹 이름에 공백이 들어갈 수 있어 뒤쪽 고정 열(멤버 수 ~ Que Len)부터 맞춘다.
"""

from __future__ import annotations

import re

from ..models import ParseResult

ROW_RE = re.compile(
    r"^\s*(?P<group>\d+)\s+(?P<tac>\S+)\s+(?P<type>[\w-]+)\s+(?P<name>.*?)\s+"
    r"(?P<members>\d+)\s+(?P<tn>\d+)\s+(?P<cor>\d+)\s+(?P<cdr>[yn])\s+(?P<meas>\S+)\s+(?P<dsp>[yn])\s+(?P<qlen>\d+)\s*$"
)
_HEADER = re.compile(r"^\s*(Grp\s|No\.\s+TAC\s)")
TITLE = "TRUNK GROUPS"


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="list trunk-group")
    for line in lines:
        if not line.strip() or _HEADER.match(line) or line.strip() == TITLE:
            continue
        m = ROW_RE.match(line)
        if not m:
            res.unparsed.append(line)
            continue
        d = m.groupdict()
        d["members"] = int(d["members"])
        d["name"] = d["name"].strip()
        res.records.append(d)
    return res
