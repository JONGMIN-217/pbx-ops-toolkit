"""명령줄 실행.

  cm-sat-analyze 출력.txt                # 파일
  pbpaste | cm-sat-analyze               # 클립보드(맥) -> 표준입력
  cm-sat-analyze a.txt b.txt --format csv -o 결과.csv
  python -m pbx_ops.cm_sat 출력.txt --type trunk
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .analyzer import analyze_text
from .models import Severity
from .preprocess import SHORT_TYPES
from .report import FORMATTERS
from .rules import RuleOptions


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cm-sat-analyze", description="CM SAT 출력에서 이상 항목을 표로 뽑습니다.")
    p.add_argument("files", nargs="*", help="SAT 출력 텍스트 파일 (없으면 표준입력). 여러 개면 합쳐서 교차 점검")
    p.add_argument("--type", choices=sorted(SHORT_TYPES), help="명령 줄/제목 없이 표 부분만 붙여 넣었을 때 명령 지정")
    p.add_argument("--format", choices=sorted(FORMATTERS), default="md", help="출력 형식 (기본 md)")
    p.add_argument("-o", "--output", help="결과 저장 파일 (없으면 화면 출력). csv 는 엑셀용 UTF-8 BOM 포함")
    p.add_argument("--min-release", help="IP 단말 최소 펌웨어 버전 (예: 6.8). 미만이면 '주의'")
    p.add_argument("--all-alarms", action="store_true", help="MINOR/WARNING 알람도 표에 표시 (기본: MAJOR 만)")
    p.add_argument("--fail-on", choices=["주의", "경고", "심각"],
                   help="이 심각도 이상 항목이 있으면 종료코드 2 (스크립트/정기점검 연동용)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.files:
        texts = []
        for f in args.files:
            try:
                texts.append(Path(f).read_text(encoding="utf-8", errors="replace"))
            except OSError as e:
                print(f"파일을 읽을 수 없습니다: {f} ({e})", file=sys.stderr)
                return 1
        text = "\n".join(texts)
    else:
        text = sys.stdin.read()

    forced = SHORT_TYPES[args.type] if args.type else None
    result = analyze_text(text, forced, RuleOptions(min_release=args.min_release, all_alarms=args.all_alarms))
    rendered = FORMATTERS[args.format](result)

    if args.output:
        enc = "utf-8-sig" if args.format == "csv" else "utf-8"
        Path(args.output).write_text(rendered, encoding=enc)
        print(f"저장: {args.output} (이상 항목 {len(result.findings)}건)")
    else:
        sys.stdout.write(rendered)

    if not result.parsed:
        return 1
    if args.fail_on:
        threshold = {"주의": Severity.NOTICE, "경고": Severity.WARNING, "심각": Severity.CRITICAL}[args.fail_on]
        if any(f.severity >= threshold for f in result.findings):
            return 2
    return 0
