"""cm-holiday-table: 공휴일 목록 → CM holiday-table 입력값.

  cm-holiday-table samples/holiday/kr_2027.txt
  cm-holiday-table holidays.txt --drop-weekend-only --format csv -o table.csv
  cm-holiday-table --year 2027 --extra "2027-06-03 임시공휴일"     # 내장 목록 + 추가 휴일
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from pathlib import Path

from ..textio import read_text_any
from . import builtin
from .core import InputError, build_ranges, compare, describe, parse_holidays, parse_table, plan_slots

WEEKDAY_KO = "월화수목금토일"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cm-holiday-table", description="공휴일 목록으로 CM holiday-table 입력값을 만듭니다.")
    p.add_argument("file", nargs="?", help="공휴일 목록 파일 (없으면 --year 내장 목록, 둘 다 없으면 표준입력)")
    p.add_argument("--year", type=int, help=f"프로그램에 넣어 둔 공휴일 목록 사용 (있는 연도: {', '.join(map(str, builtin.available_years()))})")
    p.add_argument("--extra", action="append", default=[], metavar="'YYYY-MM-DD 이름'",
                   help="추가 휴일 (임시공휴일·회사 휴무 등). 여러 번 쓸 수 있음")
    p.add_argument("--max-entries", type=int, default=15, help="테이블 1개 최대 줄 수 (기본 15)")
    p.add_argument("--no-bridge", action="store_true", help="주말 낀 공휴일을 묶지 않음")
    p.add_argument("--drop-weekend-only", action="store_true",
                   help="주말에만 걸친 공휴일 기간은 제외 (주말 라우팅이 따로 있을 때 줄 수 절약)")
    p.add_argument("--desc", action="store_true", help="설명 칸에 영문 공휴일 이름 넣기 (기본: 비움, 현장 관행)")
    p.add_argument("--desc-max", type=int, default=15, help="설명 칸 최대 글자 수 (기본 15)")
    p.add_argument("--number", default="1", help="테이블 번호 (표시용, 기본 1)")
    p.add_argument("--name", help="테이블 이름 (표시용, 기본: 연도)")
    p.add_argument("--current", help="현재 `display holiday-table N` 출력 파일. 새 목록과 비교해 빠진 날/남은 날 표시")
    p.add_argument("--format", choices=["text", "csv", "md"], default="text")
    p.add_argument("-o", "--output", help="저장 파일")
    return p


def render_text(rows, total_days, args, table_name) -> str:
    """`change holiday-table` 화면과 같은 배치로 출력."""
    out = [
        f"# holiday-table 입력값: {len(rows)}줄 / 한도 {args.max_entries}줄 (공휴일 {total_days}일)",
        "",
        f"    Number: {args.number:<14} Name: {table_name}",
        "",
        "    ______START_______     _______END________",
        "    Month Day Hour Min     Month Day Hour Min     Description",
    ]
    notes = []
    for i, (r, desc) in enumerate(rows, 1):
        out.append(f"    {r.start:%m}    {r.start:%d}  00   00      {r.end:%m}    {r.end:%d}  23   59     {desc}".rstrip())
        note = f"{r.start:%m/%d}({WEEKDAY_KO[r.start.weekday()]})"
        if r.days > 1:
            note += f"~{r.end:%m/%d}({WEEKDAY_KO[r.end.weekday()]}) {r.days}일"
        notes.append(f"  {i:>2}. {note}  {', '.join(r.names)}")
    out += ["", "# 참고 (입력하지 않는 부분)"] + notes
    return "\n".join(out) + "\n"


def _fmt_old(e) -> str:
    return f"{e.start[0]:02d}/{e.start[1]:02d}~{e.end[0]:02d}/{e.end[1]:02d}" if e else "-"


def render_slot_plan(current_text: str, rows, max_slots: int) -> str:
    """현재 테이블과 새 테이블을 화면 줄 번호별로 나란히 + 할 일."""
    _, _, entries = parse_table(current_text)
    plan = plan_slots(entries, rows, max_slots)
    cnt = {a: sum(1 for p in plan if p.action == a) for a in ("그대로", "변경", "추가", "지우기")}
    out = ["", f"# 줄별 작업 (change holiday-table 화면 줄 번호 기준) — 변경 {cnt['변경']}, 추가 {cnt['추가']}, "
               f"지우기 {cnt['지우기']}, 그대로 {cnt['그대로']}",
           "  줄  현재(-:빈 줄)  작업    입력값 (Month Day Hour Min / Month Day Hour Min / Description)"]
    for p in plan:
        if not p.action:
            out.append(f"  {p.slot:>2}  -")
            continue
        if p.new:
            val = f"{p.new.start:%m} {p.new.start:%d} 00 00 / {p.new.end:%m} {p.new.end:%d} 23 59"
            if p.new_desc:
                val += f" / {p.new_desc}"
        else:
            val = "줄 전체 비우기"
        if p.action == "그대로":
            val = ""
        out.append(f"  {p.slot:>2}  {_fmt_old(p.old):<11}  {p.action:<5}  {val}".rstrip())
    return "\n".join(out) + "\n"


def render_compare(current_text: str, holidays) -> str:
    number, name, entries = parse_table(current_text)
    missing, extra = compare(entries, holidays)
    year = holidays[0].day.year
    out = ["", f"# 현재 테이블(Number {number or '?'}, Name {name or '-'}, {len(entries)}줄)과 {year}년 목록 비교"]
    if not missing and not extra:
        out.append("  차이 없음")
    for h in missing:
        out.append(f"  빠짐: {h.day:%m/%d}({WEEKDAY_KO[h.day.weekday()]}) {h.name}")
    for d in extra:
        out.append(f"  공휴일 아닌 평일 포함: {d:%m/%d}({WEEKDAY_KO[d.weekday()]})")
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
        if args.file:
            text = read_text_any(args.file)
        elif args.year:
            text = builtin.holidays_text(args.year)
        else:
            text = sys.stdin.read()
    except OSError as e:
        print(f"파일을 읽을 수 없습니다: {e}", file=sys.stderr)
        return 1
    except KeyError as e:
        print(e.args[0], file=sys.stderr)
        return 1
    if args.extra:
        text = text.rstrip("\n") + "\n# 추가 휴일\n" + "\n".join(args.extra) + "\n"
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
    rows = [(r, describe(r, args.desc_max) if args.desc else "") for r in ranges]
    total_days = len({h.day for h in holidays})
    table_name = args.name or str(years[0])
    rendered = {"text": lambda: render_text(rows, total_days, args, table_name), "csv": lambda: render_csv(rows),
                "md": lambda: render_md(rows)}[args.format]()
    if args.current:
        try:
            cur = read_text_any(args.current)
            rendered += render_compare(cur, holidays)
            if args.format == "text":
                rendered += render_slot_plan(cur, rows, args.max_entries)
        except OSError as e:
            print(f"현재 테이블 파일을 읽을 수 없습니다: {e}", file=sys.stderr)
            return 1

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
