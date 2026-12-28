"""결과를 표로 출력: markdown(기본) / csv / text / json."""

from __future__ import annotations

import csv
import io
import json
import unicodedata

from .analyzer import AnalysisResult
from .models import ROW_HEADER, Severity
from .summary import item_summaries
from .trunk_groups import ordered


def _width(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in s)


def _pad(s: str, w: int) -> str:
    return s + " " * (w - _width(s))


def _severity_counts(result: AnalysisResult) -> str:
    counts = {s: 0 for s in sorted(Severity, reverse=True)}
    for f in result.findings:
        counts[f.severity] += 1
    return ", ".join(f"{s.label} {n}" for s, n in counts.items() if s != Severity.INFO or n)


def to_markdown(result: AnalysisResult, extra=()) -> str:
    lines = ["## CM SAT 점검 결과", ""]
    summary = ", ".join(f"`{c}` {n}건" for c, n in result.summary().items())
    lines.append(f"- 분석 대상: {summary or '없음'}")
    lines.append(f"- 이상 항목: 총 {len(result.findings)}건 ({_severity_counts(result)})")
    lines.append("")
    items = item_summaries(result, extra)
    if items:
        lines += ["### 항목별 요약", "", "| 항목 | 명령 | 상태 | 확인 내용 |", "|---|---|---|---|"]
        for it in items:
            lines.append(f"| {it.item} | {it.command} | {it.status} | {it.detail.replace('|', chr(92) + '|')} |")
        lines += ["", "### 이상 항목", ""]
    if result.findings:
        lines.append("| " + " | ".join(ROW_HEADER) + " |")
        lines.append("|" + "|".join("---" for _ in ROW_HEADER) + "|")
        for f in result.findings:
            cells = [c.replace("|", "\\|") for c in f.as_row()]
            lines.append("| " + " | ".join(cells) + " |")
    else:
        lines.append("이상 항목이 없습니다.")
    trunk = result.parsed.get("status trunk")
    if trunk and trunk.meta.get("groups"):
        lines += ["", "### 트렁크 그룹별 상태", "", "| 그룹 | 상태 |", "|---|---|"]
        lines += [f"| {g.label.replace('|', chr(92) + '|')} | {g.text()} |" for g in ordered(trunk.meta["groups"])]
    if result.notes:
        lines += ["", "**참고**", ""] + [f"- {n}" for n in result.notes]
    return "\n".join(lines) + "\n"


def to_csv(result: AnalysisResult) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(ROW_HEADER)
    for f in result.findings:
        w.writerow(f.as_row())
    return buf.getvalue()


def to_text(result: AnalysisResult) -> str:
    rows = [ROW_HEADER] + [f.as_row() for f in result.findings]
    widths = [max(_width(r[i]) for r in rows) for i in range(len(ROW_HEADER))]
    out = [f"[{it.status}] {it.item} ({it.command}): {it.detail}" for it in item_summaries(result)]
    out += [f"이상 항목 {len(result.findings)}건 ({_severity_counts(result)})", ""]
    for i, r in enumerate(rows):
        out.append("  ".join(_pad(c, widths[j]) for j, c in enumerate(r)).rstrip())
        if i == 0:
            out.append("  ".join("-" * w for w in widths))
    for n in result.notes:
        out.append(f"* {n}")
    return "\n".join(out) + "\n"


def to_json(result: AnalysisResult, extra=()) -> str:
    """스크립트·다른 도구 연동용. 키 이름은 영문, 값은 출력 그대로."""
    data = {
        "parsed": result.summary(),
        "items": [it.as_dict() for it in item_summaries(result, extra)],
        "findings": [{"severity": f.severity.label, "level": int(f.severity), "command": f.command,
                      "target": f.target, "item": f.item, "value": f.value, "reason": f.reason}
                     for f in result.findings],
        "notes": list(result.notes),
        "inputs": [{"file": n, "format": fmt, "command": c} for n, fmt, c in result.formats],
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


FORMATTERS = {"md": to_markdown, "csv": to_csv, "text": to_text, "json": to_json}
