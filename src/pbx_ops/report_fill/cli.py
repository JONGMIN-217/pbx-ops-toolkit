"""pbx-report-fill: SAT·G450 출력 분석 결과로 정기점검 보고서 양식을 채운다.

  pbx-report-fill --template 양식.xlsx -o 결과.xlsx --date 2026-12-09 \
      list_station.txt display_alarms.txt status_trunk.txt
  pbx-report-fill --template 양식.xlsx --dry-run *.txt      # 바꿀 칸만 확인
"""

from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path

from ..cm_sat.analyzer import analyze_texts
from ..astra import mprc as astra_mprc
from ..g450 import show as g450_show
from ..linux import resources as linux_res
from . import cti as cti_fill
from . import vtm as vtm_fill
from ..textio import read_text_any
from .fill import COVER_SHEET, MARKS, Layout, cover_date_updates, excel_serial, header_value_cells, plan_updates
from . import fields as fieldmod
from .guard import TemplateChanged, guarded_write
from .registry import RegistryError, TemplateStore
from .xlsx import read_cells, read_raw_cells, shared_string_xml, sheet_paths


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pbx-report-fill", description="SAT·G450 출력으로 정기점검 보고서 양식을 채웁니다.")
    p.add_argument("files", nargs="+", help="SAT 출력·G450 show 출력·CTI/녹취 서버 출력 텍스트 파일 (여러 개)")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--template", help="점검 보고서 양식 xlsx (원본은 수정하지 않음)")
    src.add_argument("--site", help="미리 등록한 사이트 양식 사용 (pbx_ops.report_fill.templates 로 등록)")
    p.add_argument("-o", "--output", help="결과 xlsx 경로 (기본: 양식이름_작성.xlsx)")
    p.add_argument("--sheet", default=Layout.sheet, help=f"채울 시트 이름 (기본 {Layout.sheet})")
    p.add_argument("--date", help="'점검 일자' 머리글 아래 칸(비어 있을 때만)과 표지 '확인일자'(지난 날짜가 있는 칸)에 넣을 날짜. 예) 2026-12-17")
    p.add_argument("--mark", choices=sorted(MARKS), default="ok", help="이상 없을 때 Status 표시: ok=OK(기본), check=✓")
    p.add_argument("--remark", action="store_true", help="Remark 칸에 요약(내선 수 등)도 넣기 (기본: 안 넣음, 알람은 항상 안 넣음)")
    p.add_argument("--astra-zero-ok", default="", help="CTI 시트: PID 0 이어도 되는 Astra 프로세스 (쉼표 구분, 사이트 설정과 같음)")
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
    vtm_texts = [t for _, t in texts if not astra_mprc.looks_like(t) and vtm_fill.looks_like(t)]
    cti_texts = [t for _, t in texts if t not in vtm_texts and (astra_mprc.looks_like(t) or linux_res.looks_like(t))]
    result = analyze_texts([(n, t) for n, t in texts
                            if not g450_show.looks_like_g450(t) and t not in cti_texts and t not in vtm_texts])
    if not result.parsed and not g450_texts and not cti_texts and not vtm_texts:
        print("인식한 SAT·G450·CTI·녹취 출력이 없습니다.", file=sys.stderr)
        return 1

    if args.site:
        try:
            args.template = str(TemplateStore().checked_path(args.site))
        except RegistryError as e:
            print(str(e), file=sys.stderr)
            return 1
    layout = Layout(sheet=args.sheet)
    try:
        with zipfile.ZipFile(args.template) as z:
            paths = sheet_paths(z)
            if layout.sheet not in paths:
                print(f"시트 '{layout.sheet}' 가 없습니다. 있는 시트: {', '.join(paths)}", file=sys.stderr)
                return 1
            cells = read_cells(z, paths[layout.sheet])
            cti_updates, cti_warnings, cti_path = {}, [], None
            cti_sheet = next((n for n in paths if "CTI" in n.upper()), None)
            if cti_texts and cti_sheet:
                cti_path = paths[cti_sheet]
                sst = shared_string_xml(z)
                rich = {c: sst[int(v)] for c, (t, v) in read_raw_cells(z, cti_path).items() if t == "s" and v}
                cti_updates, cti_warnings = cti_fill.plan(read_cells(z, cti_path), rich,
                                                          cti_fill.collect_inputs(cti_texts), args.astra_zero_ok)
            elif cti_texts:
                cti_warnings.append("[cti] 양식에 CTI 시트가 없어 CTI 출력은 보고서에 넣지 않음")
            vtm_updates, vtm_path = {}, None
            vtm_sheet = next((n for n in paths if vtm_fill.is_sheet(n)), None)
            if vtm_texts and vtm_sheet:
                vtm_path = paths[vtm_sheet]
                vtm_updates, vtm_warnings = vtm_fill.plan(read_cells(z, vtm_path), vtm_texts)
                cti_warnings += vtm_warnings
            elif vtm_texts:
                cti_warnings.append("[녹취] 양식에 녹취 시트가 없어 녹취 서버 출력은 보고서에 넣지 않음")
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
    warnings += cti_warnings
    if args.date:
        for coord in header_value_cells(cells, "점검 일자"):
            if not cells.get(coord, "").strip():
                updates[coord] = args.date

    for coord, text in sorted(updates.items(), key=lambda kv: (int("".join(c for c in kv[0] if c.isdigit())), kv[0])):
        print(f"{coord}: {text}")
    for coord in sorted(cover):
        print(f"{COVER_SHEET}!{coord}: {args.date}")
    for coord in sorted(cti_updates, key=lambda c: (int(c[1:]), c)):
        v = cti_updates[coord]
        shown = re.sub(r"<[^>]+>", "", v).replace(cti_fill.CHECKED_BOX, "[V]").replace(cti_fill.EMPTY_BOX, "[ ]")
        print(f"{cti_sheet}!{coord}: {shown.strip()}")
    for coord in sorted(vtm_updates, key=lambda c: (int(c[1:]), c)):
        print(f"{vtm_sheet}!{coord}: {vtm_updates[coord].strip()}")
    if not updates and not cover and not cti_updates and not vtm_updates:
        print("채울 칸이 없습니다 (Commend 열에 해당 명령이 없거나 이미 값이 있음).")
    if warnings:
        print("\n확인 사항 (보고서에는 쓰지 않음)")
        for w in warnings:
            print(f"  - {w}")
    if args.dry_run:
        return 0

    out = args.output or str(Path(args.template).with_name(Path(args.template).stem + "_작성.xlsx"))
    if args.site and not args.output:
        out = str(Path.cwd() / f"{args.site}_정기점검_{args.date or '작성'}.xlsx")
    if Path(out).resolve() == Path(args.template).resolve():
        print("결과 파일이 양식 파일과 같습니다. 다른 경로를 주세요.", file=sys.stderr)
        return 1
    by_sheet: dict[str, dict] = {layout.sheet: dict(updates)}
    if cover:
        by_sheet.setdefault(COVER_SHEET, {}).update(cover)
    if cti_updates:
        by_sheet.setdefault(cti_sheet, {}).update(cti_updates)
    if vtm_updates:
        by_sheet.setdefault(vtm_sheet, {}).update(vtm_updates)
    allowed = fieldmod.allowed(fieldmod.scan(args.template))
    try:
        dropped = guarded_write(args.template, out, by_sheet, allowed)
    except TemplateChanged as e:
        print(f"양식 보호: {e}. 결과 파일을 만들지 않았습니다.", file=sys.stderr)
        return 1
    if dropped:
        print("입력 칸 목록에 없는 칸이라 쓰지 않음: " + ", ".join(dropped))
    written = sum(len(v) for v in by_sheet.values()) - len(dropped)
    print(f"저장: {out} ({written}칸)")
    return 0
