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

경고가 100건 이상인 게이트웨이가 있으면 CM 이 줄을 깨진 채로 보낸다 (실출력 2026-12-30, 수집 원본에서 확인):
    1  0| 6|**tup|
  up
이때는 줄 대신 화면 합계로 레코드를 만든다 (번호는 알 수 없음, meta["from_totals"]).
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

_TOTALS = ("major", "minor", "warning", "links_up", "links_down")
_BROKEN = re.compile(r"\|\s*\*\*")   # 두 자리를 넘은 알람 수
_BROKEN_REST = re.compile(r"[\d|*\sa-z]+")         # 깨진 줄에서 밀려난 나머지


def _from_totals(meta: dict) -> list[dict]:
    up, down = meta["links_up"], meta["links_down"]
    rows = [{"mg": "번호 미상", "major": 0, "minor": 0, "warning": 0, "link": link}
            for link in ["up"] * up + ["down"] * down]
    if rows:
        rows[0].update({k: meta[k] for k in ("major", "minor", "warning")})
    return rows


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
    if any(_BROKEN.search(x) for x in lines) and all(k in res.meta for k in _TOTALS):
        res.records = _from_totals(res.meta)
        res.unparsed = [x for x in res.unparsed if not _BROKEN_REST.fullmatch(x)]
        res.meta["from_totals"] = 1
    return res
