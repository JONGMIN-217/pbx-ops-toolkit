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


MARKS = {"ok": "OK", "check": "✓"}


@dataclass
class ItemResult:
    key: str
    status: str | None  # 칸에 넣을 표시 (None 이면 비워 둠)
    remark: str  # --remark 일 때만 넣는 요약
    warnings: list[str]  # 화면에만 보여 줄 확인 사항 (보고서에는 안 씀)


def evaluate(result: AnalysisResult, rule: ItemRule, mark: str = "OK") -> ItemResult | None:
    """항목 판정. 해당 명령 출력이 없으면 None (칸을 건드리지 않음).

    현장 기준 (2026-12-09 확인)
    - 알람: MAJOR 아닌 알람은 보고하지 않음. MAJOR 도 현장에서 해결하고 보고서에는 기재 안 함
      → 알람 칸은 항상 표시(mark), MAJOR 가 있으면 화면에만 경고
    - 그 외: 이상 없으면 표시(mark), 이상이 있으면 칸을 비워 두고 화면에 확인 사항 출력
    - '정상' 같은 글자 대신 OK 또는 체크 표시만 씀
    """
    parsed = result.parsed.get(rule.source)
    if parsed is None:
        return None

    if rule.key == "alarms":
        major = [r for r in parsed.records if r["active"] and r["type"] == "MAJOR"]
        warns = [f"MAJOR 알람 {r['maint']} @ {r['port'] or '-'} (발생 {r['alarmed']}): 현장에서 해결 후 작성" for r in major]
        active = [r for r in parsed.records if r["active"]]
        remark = f"미해결 {len(active)}건: {alarm_summary(parsed.records)}" if active else ""
        return ItemResult(rule.key, mark, remark, warns)

    issues = _issues(result, rule.source)
    if rule.key == "station":
        issues += [f for f in result.findings if f.command == "교차 점검"]
    warns = [f"{f.target} {f.item}={f.value}: {f.reason}" for f in issues]

    recs = parsed.records
    if rule.key == "station":
        ip = sum(1 for r in recs if r["port"].startswith("S"))
        no_port = sum(1 for r in recs if r["port"] == "X")
        remark = f"내선 {len(recs)}개 (IP {ip}" + (f", 포트 미할당 {no_port}" if no_port else "") + ")"
    elif rule.key == "trunk":
        bad = sum(1 for r in recs if not r["state"].lower().startswith("in-service"))
        remark = f"멤버 {len(recs)}개 중 비정상 {bad}" if bad else f"멤버 {len(recs)}개 모두 in-service"
    else:
        remark = ""
    return ItemResult(rule.key, None if issues else mark, remark, warns)


def plan_updates(cells: dict[str, str], result: AnalysisResult, layout: Layout,
                 mark: str = "OK", with_remark: bool = False) -> tuple[dict[str, str], list[str]]:
    """바꿀 셀 목록과 화면용 확인 사항. 이미 값이 있는 칸은 건드리지 않는다."""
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
    warnings: list[str] = []
    for rule in ITEM_RULES:
        res = evaluate(result, rule, mark)
        if res is None:
            continue
        rows = rows_by_rule.get(rule.key, [])
        warnings += [f"[{rule.key}] {w}" for w in res.warnings]
        if res.status is None and rows:
            warnings.append(f"[{rule.key}] 이상 항목이 있어 {', '.join(layout.status_col + str(r) for r in rows)} 칸은 비워 둠")
        for row in rows:
            pairs = [(layout.status_col, res.status)]
            if with_remark and res.remark and rule.key != "alarms":
                pairs.append((layout.remark_col, res.remark))
            for col, text in pairs:
                coord = f"{col}{row}"
                if text and not cells.get(coord, "").strip():
                    updates[coord] = text
    return updates, warnings


def header_value_cells(cells: dict[str, str], label: str) -> list[str]:
    """'점검 일자' 같은 머리글 칸 바로 아래 칸 주소."""
    out = []
    for coord, val in cells.items():
        if val.strip() == label:
            col = re.match(r"[A-Z]+", coord).group(0)
            out.append(f"{col}{int(coord[len(col):]) + 1}")
    return out
