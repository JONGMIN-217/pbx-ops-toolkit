"""display alarms 파서.

  Port      Maintenance On  Alt   Alarm   Svc   Ack?  Date        Date
            Name        Brd? Name Type    State 1 2   Alarmed     Resolved
  001V1     MG-DS1      y         MAJOR         y     12/08/07:15 00/00/00:00

Port·Alt Name·Svc State·Ack 는 비어 있을 수 있으므로, 고정 값(알람 등급, 날짜)을
기준점으로 삼는 정규식으로 자른다. Date Resolved 가 00/00/00:00 이면 미해결.
"""

from __future__ import annotations

import re

from ..models import ParseResult

_DATE = r"\d\d/\d\d/\d\d:\d\d"
ALARM_RE = re.compile(
    r"^(?P<port>\S+)?\s+(?P<maint>[A-Z0-9][A-Z0-9-]*)\s+(?P<onbrd>[yn])\s+"
    r"(?:(?P<alt>\S+)\s+)?(?P<type>MAJOR|MINOR|WARNING|WARN)\s+"
    r"(?P<middle>.*?)\s*(?P<alarmed>" + _DATE + r")\s+(?P<resolved>" + _DATE + r")\s*$"
)
SVC_STATES = {"RDY", "OUT", "IN"}
UNRESOLVED = "00/00/00:00"


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="display alarms")
    for line in lines:
        s = line.strip()
        if not s or s.startswith(("Port", "Name")):
            continue
        m = ALARM_RE.match(line)
        if not m:
            res.unparsed.append(line)
            continue
        middle = m.group("middle").split()
        svc = middle[0] if middle and middle[0] in SVC_STATES else ""
        ack = " ".join(middle[1:] if svc else middle)
        res.records.append(
            {
                "port": m.group("port") or "",
                "maint": m.group("maint"),
                "on_board": m.group("onbrd"),
                "alt": m.group("alt") or "",
                "type": "WARNING" if m.group("type") == "WARN" else m.group("type"),
                "svc_state": svc,
                "ack": ack,
                "alarmed": m.group("alarmed"),
                "resolved": m.group("resolved"),
                "active": m.group("resolved") == UNRESOLVED,
            }
        )
    return res
