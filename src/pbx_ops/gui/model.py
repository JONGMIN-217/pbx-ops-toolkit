"""화면에 보여 줄 정기점검 결과 (tkinter 없이 시험 가능한 부분).

항목별 요약(OK/확인필요) 한 줄씩 + 항목을 고르면 그 항목의 이상 내역.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..cm_sat.analyzer import AnalysisResult, analyze_texts
from ..cm_sat.models import Finding
from ..cm_sat.summary import CHECK, UNJUDGED, ItemSummary, item_summaries
from ..cm_sat.trunk_groups import ordered
from .. import items
from ..collect import backup, runs, shell
from ..collect.devices import PROFILES
from ..linux import chrony
from ..textio import read_text_any

COLUMNS = ("솔루션", "항목", "명령", "상태", "확인 내용")
CROSS = "교차 점검"
CM, FILE_SERVER, UNKNOWN = "CM", "파일 서버", "-"  # UNKNOWN: 직접 넣은 파일이라 어느 서버인지 알 수 없음
_LABELS = [CM] + [p.label for p in PROFILES.values()] + [FILE_SERVER, UNKNOWN]
_STEMS = {g.stem: p.label for p in PROFILES.values() for g in p.groups}
_CM_FILE = re.compile(r"^(report_)?(shell|list|display|status|test|save|cert)_", re.I)
UNPARSED_LINES = 10  # 상세에 보여 줄 해석 못 한 줄 수
_CM_ITEMS = ("백업", "인증서", "게이트웨이 등록")


def solution_of(name: str, item: ItemSummary) -> str:
    """결과 파일 이름(자동 수집 규칙)과 항목 이름 → 어느 솔루션의 결과인지."""
    for stem in sorted(_STEMS, key=len, reverse=True):
        if name.lower().startswith(stem + "_"):
            return _STEMS[stem]
    if item.command == chrony.COMMAND and chrony.is_file_server(name):
        return FILE_SERVER
    if _CM_FILE.match(name) or item.item in _CM_ITEMS or item.command == chrony.COMMAND:
        return CM
    return next((label for label in _LABELS[2:-2] if item.item.startswith(label)), UNKNOWN)


def _failed_solution(where: str) -> str:
    """'AES aes1' → 'AES', 'CM Standby cm2' → 'CM Standby'."""
    return max((x for x in _LABELS if where == x or where.startswith(x + " ")), key=len, default=UNKNOWN)


@dataclass
class InspectionView:
    items: list[ItemSummary] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)  # 읽지 못한 파일
    result: AnalysisResult | None = None
    raw: dict[str, str] = field(default_factory=dict)  # 판정 안 한 항목 이름 → 원문

    def rows(self) -> list[tuple[str, str, str, str, str]]:
        return [(it.solution or UNKNOWN, it.item, it.command, it.status, it.detail) for it in self.items]

    def findings_for(self, command: str) -> list[Finding]:
        """항목의 이상 내역. 내선 항목에는 등록 교차 점검도 포함."""
        cmds = {command, CROSS} if command == "list station" else {command}
        return [f for f in self.findings if f.command in cmds]

    def detail_text(self, index: int) -> str:
        if not 0 <= index < len(self.items):
            return ""
        it = self.items[index]
        lines = [f"[{it.status}] {it.item} ({it.command})", f"  {it.detail}", ""]
        if it.item in self.raw:
            return "\n".join(lines) + self.raw[it.item]
        found = self.findings_for(it.command)
        if not found:
            lines.append("이상 내역 없음" if it.status == "OK" else "상세 내역은 위 확인 내용을 참고하세요.")
        for f in found:
            lines.append(f"- [{f.severity.label}] {f.target}  {f.item}={f.value}")
            lines.append(f"    {f.reason}")
        parsed = self.result.parsed.get(it.command) if self.result else None
        if parsed and parsed.unparsed:
            lines += ["", "해석 못 한 줄"] + [f"  {ln.strip()}" for ln in parsed.unparsed[:UNPARSED_LINES]]
        trunk = self.result.parsed.get("status trunk") if self.result and it.command == "status trunk" else None
        if trunk and trunk.meta.get("groups"):
            lines += ["", "그룹별 상태"] + [f"  {g.label}: {g.text()}" for g in ordered(trunk.meta["groups"])]
        return "\n".join(lines)

    def summary_line(self) -> str:
        if not self.items:
            return "인식한 출력이 없습니다."
        bad, skipped = (sum(1 for it in self.items if it.status == s) for s in (CHECK, UNJUDGED))
        return f"항목 {len(self.items)}개 중 확인필요 {bad}개" + (f", 판정 안 함 {skipped}개" if skipped else "")


def _unjudged(name: str, text: str) -> ItemSummary:
    """해석기가 없는 결과. 표에서 빠지면 확인한 것으로 오해하므로 한 줄로 보여 준다."""
    missing = shell.no_command(text)
    if missing:
        return ItemSummary("-", f"수집 실패 ({name})", CHECK, 0, 1, missing)
    if not text.strip():
        return ItemSummary("-", f"빈 결과 ({name})", CHECK, 0, 1, "받은 내용이 없음")
    if name.lower().startswith("display_holiday_table"):
        return ItemSummary("display holiday-table", f"공휴일 테이블 ({name})", UNJUDGED, 0, 0,
                           "정상 기준이 없는 명령, 아래 원문을 직접 확인")
    return ItemSummary("-", name, UNJUDGED, 0, 0, "정상 여부를 판단하는 기능이 없는 결과, 아래 원문을 직접 확인")


def build_view(paths: list[str], now: datetime | None = None,
               cycle: str = backup.DEFAULT_CYCLE, astra_zero_ok=None, failures=()) -> InspectionView:
    """SAT 출력은 분석기로, 셸 결과 중 백업 폴더 목록(ls -l)은 '백업' 한 줄로,
    G450 `show system`·`show mgc`·`show faults` 화면은 '게이트웨이 <이름>' 한 줄로.
    failures: 자동 수집에서 실패한 명령 (어디, 명령, 이유) → 빠진 줄 모르고 넘어가지 않게 확인필요 행으로."""
    view = InspectionView()
    texts, extra = [], []
    now = now or datetime.now()
    for p in paths:
        try:
            text = read_text_any(p)
        except OSError as e:
            view.errors.append(f"{Path(p).name}: {e}")
            continue
        item = items.other_item(Path(p).name, text, now, cycle, astra_zero_ok)
        if item:
            item.solution = solution_of(Path(p).name, item)
            if item.command in ("server", "statapp", "almdisplay", "server/statapp"):
                view.raw[item.item] = text
            extra.append(item)
        elif not analyze_texts([(Path(p).name, text)]).parsed:
            row = _unjudged(Path(p).name, text)
            row.solution = solution_of(Path(p).name, row)
            view.raw[row.item] = text
            extra.append(row)
        else:
            texts.append((Path(p).name, text))
    if any(i.item == "인증서" for i in extra):  # 만료일까지 확인했으면 목록 원문은 따로 알리지 않는다
        extra = [i for i in extra if not (i.status == UNJUDGED and "tlscertmanage" in i.item)]
    for where, cmds, error in runs.group_failures(list(failures)):
        name = cmds[0] if len(cmds) == 1 else f"{cmds[0]} 외 {len(cmds) - 1}개"
        extra.append(ItemSummary(name, f"수집 실패 ({where})", CHECK, 0, len(cmds), error, _failed_solution(where)))
    if not texts and not extra:
        return view
    result = analyze_texts(texts) if texts else AnalysisResult()
    view.result = result
    view.items = item_summaries(result, extra)
    for it in view.items[:len(view.items) - len(extra)]:
        it.solution = CM  # SAT 출력
    view.items.sort(key=lambda it: _LABELS.index(it.solution))  # 솔루션끼리 모음 (같은 솔루션 안의 순서는 그대로)
    view.findings = list(result.findings)
    view.notes = list(result.notes)
    return view
