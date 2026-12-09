"""분석 결과 → 점검 보고서 칸 값.

양식마다 행 위치가 달라도 동작하도록, 'Commend(명령)' 열의 글자로 행을 찾는다.
예) Commend 칸에 '#display alarms' 가 있는 행의 Status/Remark 를 채운다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..cm_sat.analyzer import AnalysisResult
from ..cm_sat.models import Severity
from ..cm_sat.rules import alarm_summary


@dataclass
class ItemRule:
    key: str
    command_pattern: re.Pattern  # Commend 열에서 찾을 글자
    source: str  # 분석기 명령 키


ITEM_RULES = [
    ItemRule("alarms", re.compile(r"display\s+alarms", re.I), "display alarms"),
    ItemRule("station", re.compile(r"status\s+station", re.I), "list station"),
    ItemRule("trunk", re.compile(r"list\s+trunk-group", re.I), "status trunk"),  # 시그널링 그룹 행(#test signaling-group)과 구분
]


@dataclass
class Layout:
    """시트 열 배치. 기본값은 정기점검 양식(점검내역 시트) 기준."""

    sheet: str = "점검내역"
    command_col: str = "F"
    status_col: str = "G"
    remark_col: str = "H"


def _issues(result: AnalysisResult, command: str) -> list:
    return [f for f in result.findings if f.command == command and f.severity >= Severity.NOTICE]


def item_values(result: AnalysisResult, rule: ItemRule) -> tuple[str, str] | None:
    """(Status, Remark). 해당 명령 출력이 없으면 None (칸을 건드리지 않음)."""
    parsed = result.parsed.get(rule.source)
    if parsed is None:
        return None
    issues = _issues(result, rule.source)
    if rule.key == "station" and "교차 점검" in {f.command for f in result.findings}:
        issues += [f for f in result.findings if f.command == "교차 점검"]
    status = "정상" if not issues else f"확인 필요 ({len(issues)}건)"

    if rule.key == "alarms":
        active = [r for r in parsed.records if r["active"]]
        status = "정상" if not active else f"확인 필요 ({len(active)}건)"
        remark = "미해결 알람 없음" if not active else f"미해결 {len(active)}건: {alarm_summary(parsed.records)}"
    elif rule.key == "station":
        recs = parsed.records
        ip = sum(1 for r in recs if r["port"].startswith("S"))
        no_port = sum(1 for r in recs if r["port"] == "X")
        remark = f"내선 {len(recs)}개 (IP {ip}"
        remark += f", 포트 미할당 {no_port}" if no_port else ""
        remark += ")"
        unreg = [f for f in result.findings if f.command == "교차 점검"]
        if unreg:
            remark += f", 미등록 IP 단말 {len(unreg)}"
    elif rule.key == "trunk":
        recs = parsed.records
        bad = sum(1 for r in recs if not r["state"].lower().startswith("in-service"))
        remark = f"멤버 {len(recs)}개 중 비정상 {bad}" if bad else f"멤버 {len(recs)}개 모두 in-service"
    else:
        remark = ""
    return status, remark


def plan_updates(cells: dict[str, str], result: AnalysisResult, layout: Layout) -> dict[str, str]:
    """시트 셀 값과 분석 결과로 바꿀 셀 목록을 만든다. 이미 값이 있는 칸은 건드리지 않는다."""
    rows_by_rule: dict[str, list[int]] = {}
    for coord, val in cells.items():
        col = re.match(r"[A-Z]+", coord).group(0)
        if col != layout.command_col:
            continue
        row = int(coord[len(col):])
        for rule in ITEM_RULES:
            if rule.command_pattern.search(val):
                rows_by_rule.setdefault(rule.key, []).append(row)
    updates: dict[str, str] = {}
    for rule in ITEM_RULES:
        vals = item_values(result, rule)
        if vals is None:
            continue
        for row in rows_by_rule.get(rule.key, []):
            for col, text in zip((layout.status_col, layout.remark_col), vals):
                coord = f"{col}{row}"
                if not cells.get(coord, "").strip():
                    updates[coord] = text
    return updates


def header_value_cells(cells: dict[str, str], label: str) -> list[str]:
    """'점검 일자' 같은 머리글 칸 바로 아래 칸 주소."""
    out = []
    for coord, val in cells.items():
        if val.strip() == label:
            col = re.match(r"[A-Z]+", coord).group(0)
            out.append(f"{col}{int(coord[len(col):]) + 1}")
    return out
