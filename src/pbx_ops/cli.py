"""pbx-ops: 도구 통합 실행 명령 (윈도우 단일 exe 진입점).

  pbx-ops sat      출력.txt ...            # CM SAT 출력 분석 (cm-sat-analyze)
  pbx-ops holiday  공휴일.txt [--current 현재테이블.txt]   # holiday-table 입력값 (cm-holiday-table)
  pbx-ops report   --template 양식.xlsx 출력.txt ...       # 점검 보고서 채우기 (pbx-report-fill)
  pbx-ops collect  --config site.ini [--dry-run]         # SSH 조회 명령 자동 수집
  pbx-ops vmpatch  install_vm.py [--product smgr --version 10.3]   # OVA 배포 스크립트 자동 수정
"""

from __future__ import annotations

import sys

from . import version_label
# PyInstaller 가 찾을 수 있게 정적 import (동적 import 는 exe 에 빠짐)
from .cm_sat import cli as sat_cli
from .holiday import cli as holiday_cli
from .report_fill import cli as report_cli
from .collect import cli as collect_cli
from .vmpatch import cli as vmpatch_cli

COMMANDS = {
    "sat": ("CM SAT 출력 분석 (이상 항목 표)", sat_cli),
    "holiday": ("CM holiday-table 입력값 생성·현재 테이블 비교", holiday_cli),
    "report": ("정기점검 보고서 양식(xlsx) 채우기", report_cli),
    "collect": ("SSH 로 조회 명령 자동 수집 (조회 명령만 허용)", collect_cli),
    "vmpatch": ("install_vm.py 를 OS/제품 버전별 규칙으로 수정", vmpatch_cli),
}


def usage() -> str:
    lines = [f"pbx-ops {version_label()} - 교환기 점검 도구", "", "사용법: pbx-ops <명령> [옵션]", ""]
    lines += [f"  {name:<8} {desc}" for name, (desc, _) in COMMANDS.items()]
    lines += ["", "명령별 도움말: pbx-ops <명령> --help"]
    return "\n".join(lines)


def _safe_console() -> None:
    """윈도우 콘솔/리다이렉트에서 한글·기호 출력 오류 방지."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def _launched_by_double_click() -> bool:
    """윈도우 탐색기에서 더블클릭으로 실행했는지 (콘솔이 바로 닫히는 것 방지용)."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    try:
        import ctypes

        buf = (ctypes.c_uint * 2)()
        return ctypes.windll.kernel32.GetConsoleProcessList(buf, 2) <= 1
    except Exception:
        return False


def main(argv: list[str] | None = None) -> int:
    _safe_console()
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(usage())
        if _launched_by_double_click():
            print("\n이 프로그램은 명령 프롬프트(cmd)나 PowerShell 에서 실행하세요.")
            input("Enter 키를 누르면 닫힙니다.")
        return 0
    if argv[0] in ("-V", "--version"):
        print(version_label())
        return 0
    name, rest = argv[0], argv[1:]
    if name not in COMMANDS:
        print(f"알 수 없는 명령: {name}\n", file=sys.stderr)
        print(usage(), file=sys.stderr)
        return 1
    module = COMMANDS[name][1]
    try:
        return module.main(rest)
    except SystemExit as e:  # argparse --help / 오류
        return int(e.code or 0) if isinstance(e.code, int) or e.code is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
