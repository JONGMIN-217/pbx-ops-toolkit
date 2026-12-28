"""수집 뒤 이어서: 분석(analysis.md·analysis.json) → 점검 보고서 양식 채우기.

collect 결과 폴더의 SAT 텍스트를 분석기·보고서 채우기에 넘긴다.
인증서 만료일은 분석 결과의 '항목별 요약'에 한 줄로 넣는다 (보고서 칸 연결은 양식 행 확인 후).
"""

from __future__ import annotations

import re
from contextlib import redirect_stdout
from datetime import datetime
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path

from ..cm_sat.analyzer import analyze_texts
from ..cm_sat.report import to_json, to_markdown
from ..linux import chrony
from ..textio import read_text_any
from . import backup as backup_mod
from . import certs as certs_mod
from ..report_fill import cli as report_cli
from .runner import CollectResult
from .. import items

ANALYSIS_NAME = "analysis.md"
ANALYSIS_JSON = "analysis.json"
_CELL = re.compile(r"^[A-Z]+\d+: ")


@dataclass
class PipelineResult:
    analysis: Path | None = None
    analysis_json: Path | None = None
    report: Path | None = None
    messages: list[str] = field(default_factory=list)
    ok: bool = True


def default_report_path(res: CollectResult) -> Path:
    day = res.when.strftime("%Y%m%d") if res.when else res.out_dir.name.split("_")[0]
    return res.out_dir / f"점검보고서_{day}.xlsx"


def _run(fn, argv: list[str]) -> tuple[int, str]:
    buf = StringIO()
    with redirect_stdout(buf):
        code = fn(argv)
    return code, buf.getvalue()


def backup_items(res: CollectResult, now: datetime, cycle: str = backup_mod.DEFAULT_CYCLE) -> list:
    """수집한 셸 결과 중 백업 폴더 목록(ls -l)이 있으면 '백업' 한 줄."""
    out = []
    for r in res.results:
        if r.kind == "shell" and r.ok and r.command.startswith("ls -l") and "ftp" in r.command:
            for f in r.files:
                p = res.out_dir / f
                if p.exists():
                    out.append(backup_mod.item_summary(p.read_text(encoding="utf-8"), now, cycle))
    return out


def ntp_files(res: CollectResult) -> list[Path]:
    """수집한 셸 결과 중 읽을 수 있는 chronyc sources 출력."""
    paths = [res.out_dir / f for r in res.results if r.kind == "shell" and r.ok and r.command.startswith(chrony.COMMAND)
             for f in r.files]
    return [p for p in paths if p.exists() and chrony.looks_like(p.read_text(encoding="utf-8"))]


def run(res: CollectResult, analyze: bool = False, template: str | None = None,
        report_out: str | None = None, mark: str = "ok",
        cycle: str = backup_mod.DEFAULT_CYCLE, astra_zero_ok=None) -> PipelineResult:
    out = PipelineResult()
    files = [str(p) for p in res.sat_texts() if p.exists()]
    now = res.when or datetime.now()
    extra = [certs_mod.item_summary(res.certs, now)] if res.certs else []
    extra += backup_items(res, now, cycle)
    ntp = ntp_files(res)
    extra += [chrony.item_summary(p.read_text(encoding="utf-8"), p.name) for p in ntp]
    device_files = [p for p in res.device_texts() if p.exists()]
    extra += [i for p in device_files if (i := items.other_item(p.name, p.read_text(encoding="utf-8"), now, cycle, astra_zero_ok))]
    if not files and not (analyze and extra) and not device_files:
        if analyze or template:
            out.ok = False
            out.messages.append("분석할 SAT 결과가 없습니다 (명령이 모두 실패했거나 설정에 없음).")
        return out

    if analyze:
        result = analyze_texts([(Path(f).name, read_text_any(f)) for f in files])
        md, js = res.out_dir / ANALYSIS_NAME, res.out_dir / ANALYSIS_JSON
        md.write_text(to_markdown(result, extra), encoding="utf-8")
        js.write_text(to_json(result, extra), encoding="utf-8")
        out.analysis, out.analysis_json = md, js
        out.messages.append(f"분석: {md} (+ {js.name})")
        if files and not result.parsed:
            out.ok = False
            out.messages.append("분석기가 인식한 SAT 출력이 없습니다.")

    if template and not files and not device_files:
        out.ok = False
        out.messages.append("보고서: 넣을 결과가 없어 만들지 않았습니다.")
        return out

    if template:
        dest = Path(report_out) if report_out else default_report_path(res)
        argv = ["--template", template, "-o", str(dest), "--mark", mark]
        if res.when:
            argv += ["--date", res.when.strftime("%Y-%m-%d")]
        if astra_zero_ok:
            argv += ["--astra-zero-ok", ",".join(astra_zero_ok)]
        code, text = _run(report_cli.main, argv + files + [str(p) for p in ntp + device_files])
        if code == 0 and dest.exists():
            out.report = dest
            filled = [ln for ln in text.splitlines() if _CELL.match(ln)]
            out.messages.append(f"보고서: {dest} ({len(filled)}칸)")
            if "확인 사항" in text:
                out.messages.append(text[text.index("확인 사항"):].rstrip())
        else:
            out.ok = False
            out.messages.append("보고서를 만들지 못했습니다. 양식 경로·시트 이름을 확인하세요.")
    return out
