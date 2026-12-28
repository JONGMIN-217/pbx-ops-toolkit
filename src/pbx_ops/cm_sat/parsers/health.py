"""status health 파서 (사내 CM 실출력, 2026-12-17).

                                     OCC:   0%
                   Voice System name:          Logins:01 BUSYOUT:Trk:   0  Stn:   0 Oth:   0
    Entry Time of Most Recent Traffic Overload Interval:
     Exit Time of Most Recent Traffic Overload Interval:
Cab EmTr  Maj Min Wrn PNC               Cab EmTr  Maj Min Wrn PNC

사내 CM(가상 서버 + G450)은 캐비닛 줄이 없다. 캐비닛 줄(두 칸씩 옆으로)은 공개 문서 형식 추정.
레코드 = 화면 전체 요약 1건 (occ, logins, busy_*, overload_entry/exit), 캐비닛은 meta['cabinets'].
"""

from __future__ import annotations

import re

from ..models import ParseResult

_OCC = re.compile(r"\bOCC:\s*(\d+)%")
_ALARMS = re.compile(r"ALARMS:\s*Maj:\s*(\d+)\s+Min:\s*(\d+)\s+Wrn:\s*(\d+)")  # 자동 수집 화면에만 있는 줄
_LOGINS = re.compile(r"Logins:\s*(\d+)")
_BUSY = re.compile(r"(Trk|Stn|Oth):\s*(\d+)")
_OVERLOAD = re.compile(r"^\s*(Entry|Exit) Time of Most Recent Traffic Overload Interval:\s*(.*?)\s*$")
_CAB = re.compile(r"(\d+)\s+(\S+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\S+)")
_HEADER = re.compile(r"^\s*Cab\s+EmTr\s+Maj")
_FOOTER = re.compile(r"Use 'Status Media-Gateways'", re.I)


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="status health")
    rec: dict = {"occ": None, "logins": None, "busy_trk": 0, "busy_stn": 0, "busy_oth": 0,
                 "overload_entry": "", "overload_exit": "", "major": 0}
    cabinets = []
    seen = False
    for line in lines:
        if not line.strip() or _HEADER.match(line):
            continue
        if _FOOTER.search(line):
            seen = True
            continue
        m = _OVERLOAD.match(line)
        if m:
            rec[f"overload_{m.group(1).lower()}"] = m.group(2)
            seen = True
            continue
        hit = False
        if (m := _OCC.search(line)):
            rec["occ"] = int(m.group(1))
            hit = True
        if (m := _ALARMS.search(line)):
            rec["major"] = int(m.group(1))
            hit = True
        if (m := _LOGINS.search(line)):
            rec["logins"] = int(m.group(1))
            hit = True
        if "BUSYOUT" in line:
            for k, v in _BUSY.findall(line):
                rec[f"busy_{k.lower()}"] = int(v)
            hit = True
        if hit:
            seen = True
            continue
        cabs = _CAB.findall(line)
        if cabs:
            for cab, emtr, mj, mn, wn, pnc in cabs:
                cabinets.append({"cab": cab, "emtr": emtr, "major": int(mj), "minor": int(mn),
                                 "warning": int(wn), "pnc": pnc})
            continue
        res.unparsed.append(line)
    if seen or cabinets:
        res.records.append(rec)
    res.meta["cabinets"] = cabinets
    return res
