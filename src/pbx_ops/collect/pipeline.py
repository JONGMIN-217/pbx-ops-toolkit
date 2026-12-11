"""수집 뒤 이어서: 분석(analysis.md) → 점검 보고서 양식 채우기.

collect 결과 폴더의 SAT 텍스트만 분석기·보고서 채우기에 넘긴다.
셸 결과(인증서 등)는 아직 보고서 칸과 연결하지 않음 (폴더에 파일로만 남음).
"""

from __future__ import annotations

import re
from contextlib import redirect_stdout
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path

from ..cm_sat import cli as analyze_cli
from ..report_fill import cli as report_cli
from .runner import CollectResult

ANALYSIS_NAME = "analysis.md"
_CELL = re.compile(r"^[A-Z]+\d+: ")


@dataclass
class PipelineResult:
    analysis: Path | None = None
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


def run(res: CollectResult, analyze: bool = False, template: str | None = None,
        report_out: str | None = None, mark: str = "ok") -> PipelineResult:
    out = PipelineResult()
    files = [str(p) for p in res.sat_texts() if p.exists()]
    if not files:
        if analyze or template:
            out.ok = False
            out.messages.append("분석할 SAT 결과가 없습니다 (SAT 명령이 모두 실패했거나 설정에 없음).")
        return out

    if analyze:
        target = res.out_dir / ANALYSIS_NAME
        code, _ = _run(analyze_cli.main, files + ["-o", str(target)])
        if target.exists():
            out.analysis = target
            out.messages.append(f"분석: {target}")
        if code == 1:
            out.ok = False
            out.messages.append("분석기가 인식한 SAT 출력이 없습니다.")

    if template:
        dest = Path(report_out) if report_out else default_report_path(res)
        argv = ["--template", template, "-o", str(dest), "--mark", mark]
        if res.when:
            argv += ["--date", res.when.strftime("%Y-%m-%d")]
        code, text = _run(report_cli.main, argv + files)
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
