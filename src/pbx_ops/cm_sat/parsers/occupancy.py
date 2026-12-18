"""list measurements occupancy summary 파서 (사내 CM 실출력, 2026-12-18, 3페이지).

                         OCCUPANCY SUMMARY MEASUREMENTS
                         Peak Hour For Occupancy: 600
Meas                             Total Tandem Total  Intcom Inc    Out    Pnet
Hour              Occupancy      Calls Calls  Conn   Atmpts Atmpts Atmpts Atmpts
1700                 0.40            0      0      1      1      0      0      0

레코드 = 시간대 1개 (최근 24시간). occupancy 는 % 값.
이 버전 화면은 점유율이 한 칸(합계)뿐이고 Static/CallP/SM 으로 나뉘지 않는다.
"""

from __future__ import annotations

import re

from ..models import ParseResult

_ROW = re.compile(r"^\s*(\d{1,4})\s+(\d+(?:\.\d+)?)\s+((?:\d+\s+){6}\d+)\s*$")
_PEAK = re.compile(r"Peak Hour For Occupancy:\s*(\d+)")
_DATE = re.compile(r"Date:\s*(.+?)\s*$")
_FIELDS = ("total_calls", "tandem_calls", "total_conn", "intcom_atmpts", "inc_atmpts", "out_atmpts", "pnet_atmpts")


def hour_label(hour: str) -> str:
    """'600' → '06:00', '1700' → '17:00'."""
    h = int(hour)
    return f"{h // 100:02d}:{h % 100:02d}"


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="list measurements occupancy summary")
    for line in lines:
        if not line.strip():
            continue
        m = _PEAK.search(line)
        if m:
            res.meta["peak_hour"] = m.group(1)
            continue
        m = _DATE.search(line)
        if m:
            res.meta.setdefault("date", " ".join(m.group(1).split()))
            continue
        m = _ROW.match(line)
        if m:
            rec = {"hour": m.group(1), "occupancy": float(m.group(2))}
            rec.update(dict(zip(_FIELDS, (int(x) for x in m.group(3).split()))))
            res.records.append(rec)
        # 열 머리글(Meas / Hour …)은 넘긴다
    return res


def peak(records: list[dict], meta: dict) -> dict | None:
    """피크 시간 레코드 (화면의 Peak Hour, 없으면 점유율 최대)."""
    if not records:
        return None
    hour = meta.get("peak_hour")
    for r in records:
        if r["hour"] == hour:
            return r
    return max(records, key=lambda r: r["occupancy"])
