"""화면에 보여 줄 정기점검 결과 (tkinter 없이 시험 가능한 부분).

항목별 요약(OK/확인필요) 한 줄씩 + 항목을 고르면 그 항목의 이상 내역.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..cm_sat.analyzer import AnalysisResult, analyze_texts
from ..cm_sat.models import Finding
from ..cm_sat.summary import ItemSummary, item_summaries
from ..cm_sat.trunk_groups import ordered
from ..collect import backup
from ..g450 import show as g450_show
from ..linux import chrony
from ..linux import resources as linux_res
from ..astra import mprc as astra_mprc
from ..aura import status as aura_status
from ..textio import read_text_any

COLUMNS = ("항목", "명령", "상태", "확인 내용")
CROSS = "교차 점검"


@dataclass
class InspectionView:
    items: list[ItemSummary] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)  # 읽지 못한 파일
    result: AnalysisResult | None = None

    def rows(self) -> list[tuple[str, str, str, str]]:
        return [(it.item, it.command, it.status, it.detail) for it in self.items]

    def findings_for(self, command: str) -> list[Finding]:
        """항목의 이상 내역. 내선 항목에는 등록 교차 점검도 포함."""
        cmds = {command, CROSS} if command == "list station" else {command}
        return [f for f in self.findings if f.command in cmds]

    def detail_text(self, index: int) -> str:
        if not 0 <= index < len(self.items):
            return ""
        it = self.items[index]
        lines = [f"[{it.status}] {it.item} ({it.command})", f"  {it.detail}", ""]
        found = self.findings_for(it.command)
        if not found:
            lines.append("이상 내역 없음" if it.status == "OK" else "상세 내역은 위 확인 내용을 참고하세요.")
        for f in found:
            lines.append(f"- [{f.severity.label}] {f.target}  {f.item}={f.value}")
            lines.append(f"    {f.reason}")
        trunk = self.result.parsed.get("status trunk") if self.result and it.command == "status trunk" else None
        if trunk and trunk.meta.get("groups"):
            lines += ["", "그룹별 상태"] + [f"  {g.label}: {g.text()}" for g in ordered(trunk.meta["groups"])]
        return "\n".join(lines)

    def summary_line(self) -> str:
        bad = sum(1 for it in self.items if it.status != "OK")
        return f"항목 {len(self.items)}개 중 확인필요 {bad}개" if self.items else "인식한 출력이 없습니다."


def build_view(paths: list[str], now: datetime | None = None,
               cycle: str = backup.DEFAULT_CYCLE, astra_zero_ok=None) -> InspectionView:
    """SAT 출력은 분석기로, 셸 결과 중 백업 폴더 목록(ls -l)은 '백업' 한 줄로,
    G450 `show system`·`show mgc`·`show faults` 화면은 '게이트웨이 <이름>' 한 줄로."""
    view = InspectionView()
    texts, extra = [], []
    now = now or datetime.now()
    for p in paths:
        try:
            text = read_text_any(p)
        except OSError as e:
            view.errors.append(f"{Path(p).name}: {e}")
            continue
        if backup.looks_like_listing(text):
            extra.append(backup.item_summary(text, now, cycle))
        elif g450_show.looks_like_g450(text):
            extra.append(g450_show.item_summary(text))
        elif astra_mprc.looks_like(text):
            extra.append(astra_mprc.item_summary(text, astra_zero_ok))
        elif aura_status.looks_like(text):
            extra.append(aura_status.item_summary(text))
        elif linux_res.looks_like(text):
            extra.append(linux_res.item_summary(text))
        elif chrony.looks_like(text):
            extra.append(chrony.item_summary(text, Path(p).name))
        else:
            texts.append((Path(p).name, text))
    if not texts and not extra:
        return view
    result = analyze_texts(texts)
    view.result = result
    view.items = item_summaries(result, extra)
    view.findings = list(result.findings)
    view.notes = list(result.notes)
    return view
