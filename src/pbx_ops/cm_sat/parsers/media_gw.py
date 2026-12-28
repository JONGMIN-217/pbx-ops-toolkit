"""status media-gateways 파서 (사내 CM 실출력, 2026-12-14).

                     BUSY-OUT SUMMARY     H.248 LINK SUMMARY
      Major:    0       Trunks:    1       Links Down:    0     # Logins: 01
      Minor:    0     Stations:    0         Links Up:    1
    Warning:    4
                                  GATEWAY STATUS
       Alarms          Alarms          Alarms          Alarms          Alarms
   MG Mj Mn Wn Lk  MG Mj Mn Wn Lk  MG Mj Mn Wn Lk  MG Mj Mn Wn Lk  MG Mj Mn Wn Lk
    1  0| 0| 4|up

게이트웨이는 한 줄에 5대씩 옆으로 이어진다. 레코드 = 게이트웨이 1대,
위쪽 합계(알람·busy-out·링크 수)는 meta 에 둔다.
"""

from __future__ import annotations

import re

from ..models import ParseResult

_MG = re.compile(r"(\d+)\s+(\d+)\|\s*(\d+)\|\s*(\d+)\|\s*([A-Za-z]+)")
_COUNTS = re.compile(r"(Major|Minor|Warning|Trunks|Stations|Links Down|Links Up|# Logins):\s*(\d+)")
_META_KEYS = {"Major": "major", "Minor": "minor", "Warning": "warning", "Trunks": "busy_trunks",
              "Stations": "busy_stations", "Links Down": "links_down", "Links Up": "links_up",
              "# Logins": "logins"}
_SKIP = re.compile(r"^\s*((ALARM SUMMARY\s+)?BUSY-OUT SUMMARY|GATEWAY STATUS|Alarms\s+Alarms|MG\s+Mj\s+Mn)")


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="status media-gateways")
    for line in lines:
        if not line.strip() or _SKIP.match(line):
            continue
        counts = _COUNTS.findall(line)
        if counts:
            for k, v in counts:
                res.meta[_META_KEYS[k]] = int(v)
            continue
        gws = _MG.findall(line)
        if gws:
            for mg, mj, mn, wn, lk in gws:
                res.records.append({"mg": mg, "major": int(mj), "minor": int(mn), "warning": int(wn),
                                    "link": lk.lower()})
            continue
        res.unparsed.append(line)
    return res
