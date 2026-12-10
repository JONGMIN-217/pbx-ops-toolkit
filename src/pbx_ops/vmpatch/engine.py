"""규칙 적용 엔진.

규칙 종류
- comment_call: 정규식에 맞는 줄을 `pass  # pbx-ops[<id>]: <원래 줄>` 로 바꿈
  (그 줄이 블록의 유일한 문장이어도 문법이 깨지지 않게 pass 로 대체)
- replace_function: `def <이름>(` 함수 블록 전체를 지정한 코드로 교체
  (교체한 함수 바로 위에 `# pbx-ops[<id>]` 표시를 넣어 다시 실행해도 중복 적용 안 함)

조건: os / product / version(접두어 일치). 비워 두면 항상 적용.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MARK = "pbx-ops[{id}]"


@dataclass
class Rule:
    id: str
    kind: str  # comment_call | replace_function
    description: str
    pattern: str = ""          # comment_call: 줄 정규식
    function: str = ""         # replace_function: 함수 이름
    replacement: str = ""      # replace_function: 새 함수 코드 (들여쓰기 0 기준)
    os: list[str] = field(default_factory=list)
    product: list[str] = field(default_factory=list)
    version: list[str] = field(default_factory=list)  # 접두어 ("10.3" → 10.3, 10.3.1 ...)
    required: bool = False     # 대상 코드를 못 찾으면 오류로 볼지
    needs_imports: list[str] = field(default_factory=list)  # 교체 코드가 쓰는 모듈 (없으면 맨 위 import 에 추가)

    def applies(self, os_name: str | None, product: str | None, version: str | None) -> bool:
        def match(allowed, value, prefix=False):
            if not allowed:
                return True
            if not value:
                return False
            v = value.lower()
            if prefix:
                return any(v == a.lower() or v.startswith(a.lower() + ".") for a in allowed)
            return v in (a.lower() for a in allowed)

        return (match(self.os, os_name) and match(self.product, product)
                and match(self.version, version, prefix=True))


@dataclass
class Change:
    rule: Rule
    status: str  # applied | already | not_found
    lines: list[int] = field(default_factory=list)  # 1부터, 원본 기준
    detail: str = ""


def _indent(line: str) -> str:
    return line[: len(line) - len(line.lstrip(" \t"))]


def _is_code(line: str) -> bool:
    s = line.strip()
    return bool(s) and not s.startswith("#")


def apply_comment_call(lines: list[str], rule: Rule) -> Change:
    mark = MARK.format(id=rule.id)
    rx = re.compile(rule.pattern)
    hit, already = [], False
    for i, line in enumerate(lines):
        body = line.rstrip("\r\n")
        if mark in body:
            already = True
            continue
        if not _is_code(body) or not rx.search(body):
            continue
        if body.lstrip().startswith(("def ", "class ", "@")):
            continue  # 정의부는 건드리지 않고 호출만
        if body.rstrip().endswith(("\\", "(", ",")):
            raise ValueError(f"{rule.id}: {i + 1}행이 여러 줄 문장이라 자동 처리하지 않습니다: {body.strip()}")
        eol = line[len(body):]
        lines[i] = f"{_indent(body)}pass  # {mark}: {body.strip()}{eol}"
        hit.append(i + 1)
    if hit:
        return Change(rule, "applied", hit)
    return Change(rule, "already" if already else "not_found")


def _function_block(lines: list[str], name: str) -> tuple[int, int] | None:
    rx = re.compile(rf"^([ \t]*)def\s+{re.escape(name)}\s*\(")
    for i, line in enumerate(lines):
        m = rx.match(line)
        if not m:
            continue
        base = len(m.group(1).expandtabs())
        # 데코레이터 포함
        start = i
        while start > 0 and lines[start - 1].lstrip().startswith("@"):
            start -= 1
        end = i + 1
        # 시그니처가 여러 줄이면 ':' 로 끝나는 줄까지
        j = i
        while not lines[j].rstrip().endswith(":") and j + 1 < len(lines):
            j += 1
        end = j + 1
        while end < len(lines):
            ln = lines[end]
            if _is_code(ln) and len(_indent(ln).expandtabs()) <= base:
                break
            end += 1
        # 블록 끝의 빈 줄·주석은 블록 밖으로 남김
        while end > j + 1 and not _is_code(lines[end - 1]):
            end -= 1
        return start, end
    return None


def apply_replace_function(lines: list[str], rule: Rule, eol: str) -> Change:
    mark = MARK.format(id=rule.id)
    block = _function_block(lines, rule.function)
    if block is None:
        return Change(rule, "not_found")
    start, end = block
    if any(mark in ln for ln in lines[max(start - 1, 0):end]):
        return Change(rule, "already", [start + 1])
    def_line = next(ln for ln in lines[start:end] if ln.lstrip().startswith("def "))
    ind = _indent(def_line)
    new = rule.replacement.strip("\n").splitlines()
    if not new or not new[0].lstrip().startswith(("def ", "@")):
        raise ValueError(f"{rule.id}: replacement 는 def 로 시작해야 합니다")
    out = [f"{ind}# {mark}: {rule.description}{eol}"]
    for ln in new:
        out.append((ind + ln if ln.strip() else "") + eol)
    lines[start:end] = out
    return Change(rule, "applied", [start + 1], f"{end - start}줄 → {len(out)}줄")


def ensure_imports(lines: list[str], modules: list[str], eol: str) -> list[str]:
    """모듈 수준 import 가 없으면 첫 import 줄 앞(없으면 shebang·docstring 뒤)에 추가. 추가한 모듈 목록 반환."""
    added = []
    for mod in modules:
        rx = re.compile(rf"^(import\s+([\w.]+\s*,\s*)*{re.escape(mod)}\b|from\s+{re.escape(mod)}\s+import\b)")
        if any(rx.match(ln) for ln in lines):
            continue
        idx = next((i for i, ln in enumerate(lines) if ln.startswith(("import ", "from "))), None)
        if idx is None:
            idx = 0
            while idx < len(lines) and (lines[idx].startswith("#") or not lines[idx].strip()):
                idx += 1
        lines.insert(idx, f"import {mod}  # pbx-ops: 교체 코드에 필요{eol}")
        added.append(mod)
    return added


def detect_eol(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def apply_rules(text: str, rules: list[Rule]) -> tuple[str, list[Change]]:
    eol = detect_eol(text)
    lines = text.splitlines(keepends=True)
    changes = []
    for r in rules:
        if r.kind == "comment_call":
            changes.append(apply_comment_call(lines, r))
        elif r.kind == "replace_function":
            ch = apply_replace_function(lines, r, eol)
            if ch.status == "applied" and r.needs_imports:
                added = ensure_imports(lines, r.needs_imports, eol)
                if added:
                    ch.detail = (ch.detail + f", import {', '.join(added)} 추가").lstrip(", ")
            changes.append(ch)
        else:
            raise ValueError(f"알 수 없는 규칙 종류: {r.kind}")
    return "".join(lines), changes
