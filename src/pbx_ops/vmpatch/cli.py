"""pbx-ops vmpatch: install_vm.py 를 OS/제품 버전별 규칙으로 수정.

  pbx-ops vmpatch install_vm.py --dry-run                          # CM: 변경 내용만 확인
  pbx-ops vmpatch install_vm.py                                    # CM: 백업 후 수정
  pbx-ops vmpatch install_vm.py --product smgr --version 10.3      # SMGR 10.3 규칙까지
  pbx-ops vmpatch --list-rules
"""

from __future__ import annotations

import argparse
import difflib
import shutil
import sys
from datetime import datetime
from pathlib import Path

from .engine import apply_rules
from .rules import BUILTIN_RULES, load_rules_file, select

STATUS = {"applied": "적용", "already": "이미 적용됨", "not_found": "대상 없음"}


def _compiles(text: str, name: str) -> bool:
    try:
        compile(text, name, "exec")
        return True
    except SyntaxError:
        return False


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pbx-ops vmpatch", description="install_vm.py 자동 수정 (백업·diff·중복 적용 방지)")
    p.add_argument("file", nargs="?", help="수정할 install_vm.py")
    p.add_argument("--os", dest="os_name", help="배포 호스트 OS (예: rocky, rhel)")
    p.add_argument("--product", help="제품 (예: smgr, cm, aes, sm)")
    p.add_argument("--version", help="제품 버전 (예: 10.3, 10.3.1)")
    p.add_argument("--rules", help="추가 규칙 파일(JSON). 내장 규칙과 같은 id 면 덮어씀")
    p.add_argument("--only", action="append", help="이 규칙 id 만 적용 (여러 번 지정 가능)")
    p.add_argument("--dry-run", action="store_true", help="파일을 바꾸지 않고 diff 만 출력")
    p.add_argument("--no-backup", action="store_true", help="백업 파일을 만들지 않음 (권장 안 함)")
    p.add_argument("--list-rules", action="store_true", help="규칙 목록 출력")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    rules = {r.id: r for r in BUILTIN_RULES}
    if args.rules:
        try:
            for r in load_rules_file(args.rules):
                rules[r.id] = r
        except (OSError, ValueError) as e:
            print(f"규칙 파일 오류: {e}", file=sys.stderr)
            return 2

    if args.list_rules:
        for r in rules.values():
            cond = ", ".join(f"{k}={'/'.join(v)}" for k, v in
                             (("os", r.os), ("product", r.product), ("version", r.version)) if v) or "항상"
            print(f"{r.id:<26} [{cond}] {r.description}")
        return 0
    if not args.file:
        parser.error("수정할 파일을 지정하세요")

    path = Path(args.file)
    try:
        raw = path.read_bytes()
    except OSError as e:
        print(f"파일을 읽을 수 없습니다: {e}", file=sys.stderr)
        return 2
    text = raw.decode("utf-8", "surrogateescape")

    picked = select(list(rules.values()), args.os_name, args.product, args.version, args.only)
    if not picked:
        print("조건에 맞는 규칙이 없습니다 (--os / --product / --version 확인, --list-rules 로 목록 확인)")
        return 0

    try:
        new_text, changes = apply_rules(text, picked)
    except ValueError as e:
        print(f"중단: {e}", file=sys.stderr)
        return 2

    missing_required = False
    for c in changes:
        where = f" ({', '.join(map(str, c.lines))}행)" if c.lines else ""
        extra = f" {c.detail}" if c.detail else ""
        print(f"[{STATUS[c.status]}] {c.rule.id}: {c.rule.description}{where}{extra}")
        if c.status == "not_found" and c.rule.required:
            missing_required = True
    if missing_required:
        print("※ 대상 코드를 찾지 못한 규칙이 있습니다. 스크립트 버전이 다를 수 있으니 직접 확인하세요.")

    if new_text == text:
        print("변경 없음.")
        return 1 if missing_required else 0

    diff = difflib.unified_diff(text.splitlines(), new_text.splitlines(),
                                f"{path.name} (원본)", f"{path.name} (수정)", lineterm="")
    print("\n".join(diff))

    if _compiles(text, path.name) and not _compiles(new_text, path.name):
        print("중단: 수정 후 파이썬 문법 오류가 생겨 저장하지 않았습니다.", file=sys.stderr)
        return 2

    if args.dry_run:
        print("--dry-run: 파일을 바꾸지 않았습니다.")
        return 1 if missing_required else 0

    if not args.no_backup:
        backup = path.with_name(f"{path.name}.bak-{datetime.now():%Y%m%d_%H%M%S}")
        shutil.copy2(path, backup)
        print(f"백업: {backup}")
    path.write_bytes(new_text.encode("utf-8", "surrogateescape"))
    print(f"수정 완료: {path}")
    return 1 if missing_required else 0


if __name__ == "__main__":
    raise SystemExit(main())
