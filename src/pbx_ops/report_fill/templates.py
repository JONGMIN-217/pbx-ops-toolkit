"""사이트별 점검 문서 양식 등록·확인.

  python -m pbx_ops.report_fill.templates register 사이트이름 양식.xlsx [--replace]
  python -m pbx_ops.report_fill.templates list
  python -m pbx_ops.report_fill.templates fields 사이트이름     # 입력 가능한 칸 목록
  python -m pbx_ops.report_fill.templates remove 사이트이름
등록한 양식은 고치지 않는다. 보고서는 `python -m pbx_ops.report_fill --site 사이트이름 ...` 로 새 파일에 만든다.
"""

from __future__ import annotations

import argparse
import sys

from . import fields as fieldmod
from .registry import RegistryError, TemplateStore

KIND_KO = {"status": "결과(OK/✓)", "value": "계산 값", "check": "체크", "remark": "Remark", "date": "날짜"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pbx-report-templates", description="사이트별 점검 문서 양식 등록")
    p.add_argument("--dir", help="저장 폴더 (기본: %%APPDATA%%\\pbx-ops\\templates)")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register", help="양식 등록 (읽기 전용 사본 + 지문 저장)")
    r.add_argument("site")
    r.add_argument("xlsx")
    r.add_argument("--replace", action="store_true", help="이미 있으면 교체")
    sub.add_parser("list", help="등록한 양식 목록")
    f = sub.add_parser("fields", help="입력 가능한 칸 목록")
    f.add_argument("site")
    d = sub.add_parser("remove", help="등록 삭제")
    d.add_argument("site")
    args = p.parse_args(argv)
    store = TemplateStore(args.dir)
    try:
        if args.cmd == "register":
            reg = store.register(args.site, args.xlsx, args.replace)
            print(f"등록: {reg.site} ← {reg.original_name} (입력 칸 {reg.field_count}개, 지문 {reg.sha256[:12]})")
        elif args.cmd == "list":
            regs = store.list()
            if not regs:
                print("등록한 양식이 없습니다.")
            for reg in regs:
                print(f"{reg.site}\t{reg.original_name}\t입력 칸 {reg.field_count}개\t{reg.registered_at}")
        elif args.cmd == "fields":
            for fd in fieldmod.scan(str(store.checked_path(args.site))):
                print(f"{fd.sheet}!{fd.coord}\t{KIND_KO[fd.kind]}\t{fd.label}")
        elif args.cmd == "remove":
            store.remove(args.site)
            print(f"삭제: {args.site}")
    except RegistryError as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
