"""pbx-report-fill: SAT·G450 출력 분석 결과로 정기점검 보고서 양식을 채운다.

  pbx-report-fill --template 양식.xlsx -o 결과.xlsx --date 2026-12-09 \
      list_station.txt display_alarms.txt status_trunk.txt
  pbx-report-fill --template 양식.xlsx --dry-run *.txt      # 바꿀 칸만 확인
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

from ..cm_sat.analyzer import analyze_texts
from ..g450 import show as g450_show
from ..textio import read_text_any
from .fill import COVER_SHEET, MARKS, Layout, cover_date_updates, excel_serial, header_value_cells, plan_updates
from .xlsx import read_cells, read_raw_cells, sheet_paths, write_copy


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pbx-report-fill", description="SAT·G450 출력으로 정기점검 보고서 양식을 채웁니다.")
    p.add_argument("files", nargs="+", help="SAT 출력·G450 show 출력 텍스트 파일 (여러 개)")
    p.add_argument("--template", required=True, help="점검 보고서 양식 xlsx (원본은 수정하지 않음)")
    p.add_argument("-o", "--output", help="결과 xlsx 경로 (기본: 양식이름_작성.xlsx)")
    p.add_argument("--sheet", default=Layout.sheet, help=f"채울 시트 이름 (기본 {Layout.sheet})")
    p.add_argument("--date", help="'점검 일자' 머리글 아래 칸(비어 있을 때만)과 표지 '확인일자'(지난 날짜가 있는 칸)에 넣을 날짜. 예) 2026-12-17")
    p.add_argument("--mark", choices=sorted(MARKS), default="ok", help="이상 없을 때 Status 표시: ok=OK(기본), check=✓")
    p.add_argument("--remark", action="store_true", help="Remark 칸에 요약(내선 수 등)도 넣기 (기본: 안 넣음, 알람은 항상 안 넣음)")
    p.add_argument("--dry-run", action="store_true", help="파일을 만들지 않고 바꿀 칸만 출력")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    texts = []
    for f in args.files:
        try:
            texts.append((Path(f).name, read_text_any(f)))
        except OSError as e:
            print(f"파일을 읽을 수 없습니다: {f} ({e})", file=sys.stderr)
            return 1
    g450_texts = [t for _, t in texts if g450_show.looks_like_g450(t)]
    result = analyze_texts([(n, t) for n, t in texts if not g450_show.looks_like_g450(t)])
    if not result.parsed and not g450_texts:
        print("인식한 SAT·G450 출력이 없습니다.", file=sys.stderr)
        return 1

    layout = Layout(sheet=args.sheet)
    try:
        with zipfile.ZipFile(args.template) as z:
            paths = sheet_paths(z)
            if layout.sheet not in paths:
                print(f"시트 '{layout.sheet}' 가 없습니다. 있는 시트: {', '.join(paths)}", file=sys.stderr)
                return 1
            cells = read_cells(z, paths[layout.sheet])
            cover = {}
            if args.date and COVER_SHEET in paths:
                serial = excel_serial(args.date)
                if serial is None:
                    print(f"표지 확인일자: 날짜 형식을 몰라 건너뜀 ({args.date}, 예: 2026-12-17)")
                else:
                    cover = cover_date_updates(read_raw_cells(z, paths[COVER_SHEET]),
                                               read_cells(z, paths[COVER_SHEET]), serial)
    except (OSError, zipfile.BadZipFile, KeyError) as e:
        print(f"양식 파일을 열 수 없습니다: {e}", file=sys.stderr)
        return 1

    updates, warnings = plan_updates(cells, result, layout, MARKS[args.mark], args.remark, g450_texts)
    if args.date:
        for coord in header_value_cells(cells, "점검 일자"):
            if not cells.get(coord, "").strip():
                updates[coord] = args.date

    for coord, text in sorted(updates.items(), key=lambda kv: (int("".join(c for c in kv[0] if c.isdigit())), kv[0])):
        print(f"{coord}: {text}")
    for coord in sorted(cover):
        print(f"{COVER_SHEET}!{coord}: {args.date}")
    if not updates and not cover:
        print("채울 칸이 없습니다 (Commend 열에 해당 명령이 없거나 이미 값이 있음).")
    if warnings:
        print("\n확인 사항 (보고서에는 쓰지 않음)")
        for w in warnings:
            print(f"  - {w}")
    if args.dry_run:
        return 0

    out = args.output or str(Path(args.template).with_name(Path(args.template).stem + "_작성.xlsx"))
    if Path(out).resolve() == Path(args.template).resolve():
        print("결과 파일이 양식 파일과 같습니다. 다른 경로를 주세요.", file=sys.stderr)
        return 1
    write_copy(args.template, out, paths[layout.sheet], updates,
               {paths[COVER_SHEET]: cover} if cover else None)
    print(f"저장: {out} ({len(updates) + len(cover)}칸)")
    return 0
