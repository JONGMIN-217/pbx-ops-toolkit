"""cm-holiday-table: 공휴일 목록 → CM holiday-table 입력값.

  cm-holiday-table samples/holiday/kr_2027.txt
  cm-holiday-table holidays.txt --drop-weekend-only --format csv -o table.csv
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from pathlib import Path

from .core import InputError, build_ranges, describe, parse_holidays

WEEKDAY_KO = "월화수목금토일"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cm-holiday-table", description="공휴일 목록으로 CM holiday-table 입력값을 만듭니다.")
    p.add_argument("file", nargs="?", help="공휴일 목록 파일 (없으면 표준입력)")
    p.add_argument("--max-entries", type=int, default=15, help="테이블 1개 최대 줄 수 (기본 15)")
    p.add_argument("--no-bridge", action="store_true", help="주말 낀 공휴일을 묶지 않음")
    p.add_argument("--drop-weekend-only", action="store_true",
                   help="주말에만 걸친 공휴일 기간은 제외 (주말 라우팅이 따로 있을 때 줄 수 절약)")
    p.add_argument("--desc-max", type=int, default=15, help="설명 칸 최대 글자 수 (기본 15)")
    p.add_argument("--format", choices=["text", "csv", "md"], default="text")
    p.add_argument("-o", "--output", help="저장 파일")
    return p


def render_text(rows, total_days, args) -> str:
    out = [
        f"holiday-table 입력값: {len(rows)}줄 / 한도 {args.max_entries}줄 (공휴일 {total_days}일)",
        "",
        "        START                  END",
        "  No  Month Day Hour Min    Month Day Hour Min   Description       (참고)",
    ]
    for i, (r, desc) in enumerate(rows, 1):
        note = f"{r.start:%m/%d}({WEEKDAY_KO[r.start.weekday()]})"
        if r.days > 1:
            note += f"~{r.end:%m/%d}({WEEKDAY_KO[r.end.weekday()]}) {r.days}일"
        out.append(
            f"  {i:>2}   {r.start:%m}   {r.start:%d}   00   00      {r.end:%m}   {r.end:%d}   23   59   "
            f"{desc:<{args.desc_max}}   {note} {', '.join(r.names)}".rstrip()
        )
    return "\n".join(out) + "\n"


def render_csv(rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["No", "Start Month", "Start Day", "Start Hour", "Start Min",
                "End Month", "End Day", "End Hour", "End Min", "Description", "원래 이름", "일수"])
    for i, (r, desc) in enumerate(rows, 1):
        w.writerow([i, f"{r.start:%m}", f"{r.start:%d}", "00", "00", f"{r.end:%m}", f"{r.end:%d}", "23", "59",
                    desc, " / ".join(r.names), r.days])
    return buf.getvalue()


def render_md(rows) -> str:
    out = ["| No | 시작 | 종료 | Description | 원래 이름 | 일수 |", "|---|---|---|---|---|---|"]
    for i, (r, desc) in enumerate(rows, 1):
        out.append(f"| {i} | {r.start:%m/%d} 00:00 | {r.end:%m/%d} 23:59 | {desc} | {' / '.join(r.names)} | {r.days} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        text = Path(args.file).read_text(encoding="utf-8") if args.file else sys.stdin.read()
    except OSError as e:
        print(f"파일을 읽을 수 없습니다: {e}", file=sys.stderr)
        return 1
    try:
        holidays = parse_holidays(text)
    except InputError as e:
        print(f"입력 오류: {e}", file=sys.stderr)
        return 1
    if not holidays:
        print("공휴일이 없습니다.", file=sys.stderr)
        return 1

    years = sorted({h.day.year for h in holidays})
    if len(years) > 1:
        print(f"주의: 여러 해({', '.join(map(str, years))})가 섞여 있습니다. holiday-table 에는 연도 칸이 없습니다.",
              file=sys.stderr)

    ranges = build_ranges(holidays, bridge_weekends=not args.no_bridge, drop_weekend_only=args.drop_weekend_only)
    rows = [(r, describe(r, args.desc_max)) for r in ranges]
    total_days = len({h.day for h in holidays})
    rendered = {"text": lambda: render_text(rows, total_days, args), "csv": lambda: render_csv(rows),
                "md": lambda: render_md(rows)}[args.format]()

    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8-sig" if args.format == "csv" else "utf-8")
        print(f"저장: {args.output} ({len(rows)}줄)")
    else:
        sys.stdout.write(rendered)

    if len(rows) > args.max_entries:
        hint = "" if args.drop_weekend_only else " --drop-weekend-only 로 주말만 걸친 줄을 빼거나,"
        print(f"한도 초과: {len(rows)}줄 > {args.max_entries}줄.{hint} 테이블을 2개로 나누세요.", file=sys.stderr)
        return 2
    return 0
