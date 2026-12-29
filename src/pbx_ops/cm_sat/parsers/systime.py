"""display time 과 save translation 결과 화면 파서 (사내 CM 실출력, 2026-12-28).

                               DATE AND TIME          (자동 수집 화면에만 있는 제목, 2026-12-29)
        DATE
            Day of the Week: Monday         Month: December
           Day of the Month: 28              Year: 2026
        TIME
            Hour: 17  Minute: 22    Second: 55   Type: Standard
                        Daylight Saving Rule: 0
  WARNING: Changing the date or time may impact BCMS, CDR, SCHEDULED EVENTS,
           and MEASUREMENTS

           Command Completion Status                                 Error Code
           Success, see SMI File Synchronization for LSP/ESS status  0

CM 시각은 비교할 시각이 있어야 맞는지 알 수 있다. 자동 수집은 명령을 보내고 받은 PC 시각을 파일 끝에 적어 둔다(pc_line).
"""

from __future__ import annotations

import re
from datetime import datetime

from ..models import ParseResult

TIME, SAVE = "display time", "save translation"
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december"]
_FIELD = re.compile(r"(Day of the Week|Month|Day of the Month|Year|Hour|Minute|Second|Type|Daylight Saving Rule):\s*(\S*)")
_FIXED = re.compile(r"^\s*(DATE AND TIME|DATE|TIME|WARNING: Changing the date or time.*|and MEASUREMENTS)\s*$")
_PC = re.compile(r"^수집 PC 시각: (\S+ \S+) ~ (\S+ \S+)$")
_PC_FORMAT = "%Y-%m-%d %H:%M:%S"
_SAVE_HEADER = re.compile(r"^\s*Command Completion Status\s+Error Code\s*$")
_SAVE_ROW = re.compile(r"^\s*(?P<status>\S.*?)\s{2,}(?P<code>\S+)\s*$")


def pc_line(start: datetime, end: datetime) -> str:
    """자동 수집이 display time 결과 끝에 붙이는 줄."""
    return f"수집 PC 시각: {start.strftime(_PC_FORMAT)} ~ {end.strftime(_PC_FORMAT)}\n"


def parse_time(lines: list[str]) -> ParseResult:
    res = ParseResult(command=TIME)
    got: dict[str, str] = {}
    pc = None
    for line in lines:
        if m := _PC.match(line.strip()):
            pc = tuple(datetime.strptime(t, _PC_FORMAT) for t in m.groups())
        elif not line.strip() or _FIXED.match(line):
            continue
        elif (found := _FIELD.findall(line)) and not _FIELD.sub("", line).strip():
            got.update(found)
        else:
            res.unparsed.append(line)
    try:
        when = datetime(int(got["Year"]), _MONTHS.index(got["Month"].lower()) + 1, int(got["Day of the Month"]),
                        int(got["Hour"]), int(got["Minute"]), int(got["Second"]))
    except (KeyError, ValueError):
        return res  # 레코드 없음 → 확인필요
    diff = None
    if pc:  # 명령을 보내고 받는 사이의 시각이면 0
        diff = int(max((pc[0] - when).total_seconds(), (when - pc[1]).total_seconds(), 0))
    res.records.append({"time": when.strftime(_PC_FORMAT), "type": got.get("Type", ""),
                        "pc_time": pc[1].strftime(_PC_FORMAT) if pc else "", "diff": diff})
    return res


def parse_save(lines: list[str]) -> ParseResult:
    res = ParseResult(command=SAVE)
    for line in lines:
        if not line.strip() or _SAVE_HEADER.match(line):
            continue
        if m := _SAVE_ROW.match(line):
            res.records.append(m.groupdict())
        else:
            res.unparsed.append(line)
    return res
