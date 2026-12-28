"""출력 파일들 + 양식 → 시트별로 넣을 값 계획 (CLI·승인 화면 공통).

쓰기는 하지 않는다. 쓰기는 guard.guarded_write 로만 (입력 가능한 칸만, 양식 보호).
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass, field

from ..astra import mprc as astra_mprc
from ..cm_sat.analyzer import AnalysisResult, analyze_texts
from ..g450 import show as g450_show
from ..linux import chrony
from ..linux import resources as linux_res
from . import cti as cti_fill
from . import vtm as vtm_fill
from .fill import COVER_SHEET, Layout, cover_date_updates, excel_serial, header_value_cells, plan_updates
from .xlsx import read_cells, read_raw_cells, shared_string_xml, sheet_paths


class PlanError(Exception):
    pass


@dataclass
class ReportPlan:
    template: str
    layout: Layout
    by_sheet: dict[str, dict] = field(default_factory=dict)  # 시트 이름 → {칸: 값}
    warnings: list[str] = field(default_factory=list)  # 화면용 확인 사항 (보고서에는 안 씀)
    notes: list[str] = field(default_factory=list)  # 진행 안내 (날짜 형식 등)
    result: AnalysisResult | None = None
    g450_texts: list[str] = field(default_factory=list)
    cti_texts: list[str] = field(default_factory=list)
    vtm_texts: list[str] = field(default_factory=list)
    ntp_texts: list[tuple[str, str]] = field(default_factory=list)  # chronyc 출력 (파일 이름, 내용)
    cells: dict[str, dict[str, str]] = field(default_factory=dict)  # 시트 이름 → 양식 칸 글자
    rich: dict[str, dict[str, str]] = field(default_factory=dict)  # 시트 이름 → 칸 → 서식 XML(shared string)
    texts: list[tuple[str, str]] = field(default_factory=list)  # (파일 이름, 내용) 원본 그대로
    cti_sheet: str | None = None
    vtm_sheet: str | None = None

    def count(self) -> int:
        return sum(len(v) for v in self.by_sheet.values())


def is_cm_shell(name: str) -> bool:
    return name.lower().startswith("shell_")


def split_texts(texts: list[tuple[str, str]]) -> tuple[list[tuple[str, str]], list[str], list[str], list[str]]:
    """(SAT 분석용, G450, CTI, 녹취).

    자동 수집의 CM 셸 결과(shell_df_h.txt 등)는 CTI·녹취 서버의 디스크 값으로 쓰지 않는다."""
    g450 = [t for _, t in texts if g450_show.looks_like_g450(t)]
    vtm = [t for n, t in texts if not is_cm_shell(n) and not astra_mprc.looks_like(t) and vtm_fill.looks_like(t)]
    cti = [t for n, t in texts if not is_cm_shell(n) and t not in vtm and (astra_mprc.looks_like(t) or linux_res.looks_like(t))]
    sat = [(n, t) for n, t in texts if t not in g450 and t not in cti and t not in vtm]
    return sat, g450, cti, vtm


def plan_report(template: str, texts: list[tuple[str, str]], mark: str = "OK", with_remark: bool = False,
                date: str | None = None, astra_zero_ok: str = "", sheet: str = Layout.sheet) -> ReportPlan:
    sat, g450, cti, vtm = split_texts(texts)
    ntp = [(n, t) for n, t in sat if chrony.looks_like(t)]
    result = analyze_texts([x for x in sat if x not in ntp])
    if not result.parsed and not g450 and not cti and not vtm and not ntp:
        raise PlanError("인식한 SAT·G450·CTI·녹취·NTP 출력이 없습니다.")
    plan = ReportPlan(template, Layout(sheet=sheet), result=result, g450_texts=g450, cti_texts=cti, vtm_texts=vtm,
                      ntp_texts=ntp, texts=list(texts))
    try:
        with zipfile.ZipFile(template) as z:
            paths = sheet_paths(z)
            if sheet not in paths:
                raise PlanError(f"시트 '{sheet}' 가 없습니다. 있는 시트: {', '.join(paths)}")
            sst = shared_string_xml(z)
            for name, path in paths.items():
                plan.cells[name] = read_cells(z, path)
                plan.rich[name] = {c: sst[int(v)] for c, (t, v) in read_raw_cells(z, path).items()
                                   if t == "s" and v and int(v) < len(sst)}
            plan.cti_sheet = next((n for n in paths if "CTI" in n.upper()), None)
            plan.vtm_sheet = next((n for n in paths if vtm_fill.is_sheet(n)), None)
            cover_raw = read_raw_cells(z, paths[COVER_SHEET]) if COVER_SHEET in paths else None
    except (OSError, zipfile.BadZipFile, KeyError) as e:
        raise PlanError(f"양식 파일을 열 수 없습니다: {e}") from e

    cells = plan.cells[sheet]
    updates, warnings = plan_updates(cells, result, plan.layout, mark, with_remark, g450, ntp)
    if date:
        for coord in header_value_cells(cells, "점검 일자"):
            if not cells.get(coord, "").strip():
                updates[coord] = date
    plan.by_sheet[sheet] = updates
    if cti and plan.cti_sheet:
        up, w = cti_fill.plan(plan.cells[plan.cti_sheet], plan.rich[plan.cti_sheet],
                              cti_fill.collect_inputs(cti), astra_zero_ok)
        plan.by_sheet[plan.cti_sheet] = up
        warnings += w
    elif cti:
        warnings.append("[cti] 양식에 CTI 시트가 없어 CTI 출력은 보고서에 넣지 않음")
    if vtm and plan.vtm_sheet:
        up, w = vtm_fill.plan(plan.cells[plan.vtm_sheet], vtm)
        plan.by_sheet[plan.vtm_sheet] = up
        warnings += w
    elif vtm:
        warnings.append("[녹취] 양식에 녹취 시트가 없어 녹취 서버 출력은 보고서에 넣지 않음")
    if date and cover_raw is not None:
        serial = excel_serial(date)
        if serial is None:
            plan.notes.append(f"표지 확인일자: 날짜 형식을 몰라 건너뜀 ({date}, 예: 2026-12-17)")
        else:
            cover = cover_date_updates(cover_raw, plan.cells[COVER_SHEET], serial)
            if cover:
                plan.by_sheet.setdefault(COVER_SHEET, {}).update(cover)
    plan.warnings = warnings
    plan.by_sheet = {k: v for k, v in plan.by_sheet.items() if v}
    return plan
