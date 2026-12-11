"""ASA 내보내기 형식 판별과 필드형 파서.

지원 형식 (사내 CM 실샘플 기준, 2026-12)
- screen : Report → export screen capture to file. 화면 배치 그대로 (기존 preprocess/parsers 사용)
- fields : Report → export fields to file. 첫 줄 "12-9-2026  11:30 AM  -  Report for Voice System name:",
           이후 줄마다 "값","값",... (열 이름 없음 → 열 수·내용으로 명령 판별)
- export_data : Export data. 첫 줄이 열 이름인 CSV ("Extension","Type","Port","Name",...)

fields/export_data 는 화면 형식 파서와 같은 레코드(dict) 모양으로 바꿔서 판정·보고서 코드를 그대로 쓴다.
"""

from __future__ import annotations

import csv
import io
import re

from .models import ParseResult

_FIELDS_HEADER = re.compile(r"^\s*\d{1,2}-\d{1,2}-\d{4}\s+\d{1,2}:\d{2}\s*[AP]M\s+-\s+Report for", re.I)
_ALARM_TYPES = {"MAJOR", "MINOR", "WARNING", "WARN"}

# export data 열 이름 → 공통 레코드 키
EXPORT_STATION_COLUMNS = {
    "Extension": "ext",
    "Port": "port",
    "Name": "name",
    "Type": "type",
    "Hunt-to Station": "hunt_to",
}


def _content_lines(text: str) -> list[str]:
    lines = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return [l for l in lines if l.strip() and not l.lstrip().startswith("#")]


def detect_format(text: str) -> str:
    """'fields' | 'export_data' | 'screen'."""
    lines = _content_lines(text)
    if not lines:
        return "screen"
    first = lines[0]
    if _FIELDS_HEADER.match(first):
        if len(lines) == 1 or lines[1].lstrip().startswith('"'):
            return "fields"
    if first.startswith('"') and len(lines) >= 1:
        row = next(csv.reader([first]))
        if row and row[0] in ("Extension",) and len(row) > 3:
            return "export_data"
    return "screen"


def _rows(lines: list[str]) -> list[list[str]]:
    return list(csv.reader(io.StringIO("\n".join(lines))))


def guess_fields_command(rows: list[list[str]], name_hint: str = "") -> str | None:
    """열 수·값으로 명령 추정. 파일 이름(report_list_station 등)이 있으면 먼저 본다."""
    hint = name_hint.lower().replace("-", "_")
    for key, cmd in (("holiday", "display holiday-table"), ("alarm", "display alarms"),
                     ("station", "list station"), ("trunk", "status trunk")):
        if key in hint and not ("registered" in hint and key == "station"):
            return cmd
    if not rows:
        return None
    r = rows[0]
    if len(r) >= 16 and r[4] in _ALARM_TYPES:
        return "display alarms"
    if len(r) >= 11 and (len(r) - 2) % 9 == 0 and all(re.fullmatch(r"\d{2}", v) for v in r[2:6]):
        return "display holiday-table"
    if len(r) >= 8 and re.fullmatch(r"\d{3,13}", r[0]):
        return "list station"
    return None


# ---------------------------------------------------------------- fields 파서
def parse_fields_station(rows: list[list[str]]) -> ParseResult:
    """list station (fields): 0 Ext, 1 Port, 2 Name, 3 Room, 4 Cv1(Coverage Path), 5 COR,
    6 Hunt-to, 7 Type, 8 Surv GK NN, 9 Move, ... (실샘플로 확인한 열 순서)"""
    res = ParseResult(command="list station")
    for r in rows:
        if len(r) < 8 or not re.fullmatch(r"\d{3,13}", r[0]):
            res.unparsed.append(",".join(r))
            continue
        res.records.append({"ext": r[0], "port": r[1], "name": r[2], "type": r[7], "hunt_to": r[6]})
    return res


def parse_fields_alarms(rows: list[list[str]]) -> ParseResult:
    """display alarms (fields): Port, Mtce Name, On Brd, Alt Name, Alarm Type, Svc State, Ack1, Ack2,
    Alarmed(월,일,시,분), Resolved(월,일,시,분)"""
    res = ParseResult(command="display alarms")
    for r in rows:
        if len(r) < 16 or r[4] not in _ALARM_TYPES:
            res.unparsed.append(",".join(r))
            continue
        alarmed = f"{r[8]}/{r[9]}/{r[10]}:{r[11]}"
        resolved = f"{r[12]}/{r[13]}/{r[14]}:{r[15]}"
        res.records.append({
            "port": r[0], "maint": r[1], "on_board": r[2], "alt": r[3],
            "type": "WARNING" if r[4] == "WARN" else r[4],
            "svc_state": r[5], "ack": " ".join(a for a in (r[6], r[7]) if a),
            "alarmed": alarmed, "resolved": resolved, "active": resolved == "00/00/00:00",
        })
    return res


def parse_fields_holiday(rows: list[list[str]]) -> ParseResult:
    """display holiday-table (fields): 번호, 이름, 이후 (시작 월·일·시·분, 끝 월·일·시·분, 설명) × N.
    빈 칸 항목은 건너뜀. 레코드 1개 = 테이블 1개 (entries 목록 포함)."""
    res = ParseResult(command="display holiday-table")
    for r in rows:
        if len(r) < 2:
            continue
        entries = []
        for slot, i in enumerate(range(2, len(r) - 8, 9), 1):
            g = r[i:i + 9]
            if not all(g[:8]):
                continue
            entries.append({"slot": slot, "start": (int(g[0]), int(g[1])), "end": (int(g[4]), int(g[5])),
                            "start_time": f"{g[2]}:{g[3]}", "end_time": f"{g[6]}:{g[7]}", "description": g[8]})
        res.records.append({"number": r[0], "name": r[1], "entries": entries})
    return res


FIELDS_PARSERS = {
    "list station": parse_fields_station,
    "display alarms": parse_fields_alarms,
    "display holiday-table": parse_fields_holiday,
}


def parse_fields(text: str, name_hint: str = "", forced_command: str | None = None) -> ParseResult | None:
    lines = _content_lines(text)
    body = [l for l in lines if not _FIELDS_HEADER.match(l)]
    rows = _rows(body)
    cmd = forced_command or guess_fields_command(rows, name_hint)
    parser = FIELDS_PARSERS.get(cmd or "")
    if parser is None:
        return None
    return parser(rows)


# ---------------------------------------------------------------- export data 파서
def parse_export_station(text: str) -> ParseResult:
    """export data (station): 열 이름으로 찾아 공통 키로 바꾸고, 나머지 열은 extra 에 보관."""
    res = ParseResult(command="list station")
    rows = _rows(_content_lines(text))
    if not rows:
        return res
    header = rows[0]
    idx = {c: i for i, c in enumerate(header)}
    for r in rows[1:]:
        if not any(r):
            continue
        r = r + [""] * (len(header) - len(r))
        rec = {key: r[idx[col]] if col in idx else "" for col, key in EXPORT_STATION_COLUMNS.items()}
        rec["extra"] = {c: r[i] for c, i in idx.items() if r[i] != "" and c not in EXPORT_STATION_COLUMNS}
        res.records.append(rec)
    return res


def parse_export_data(text: str) -> ParseResult | None:
    rows = _rows(_content_lines(text)[:1])
    header = rows[0] if rows else []
    if header and header[0] == "Extension" and "Port" in header:
        return parse_export_station(text)
    return None
