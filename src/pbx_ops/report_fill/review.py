"""승인 화면용 입력 제안 (사용자 12-22).

프로그램은 칸마다 넣을 값과 근거(알람·재기동 이력 등)를 제안하고, 작업자가 승인한 칸만 문서에 넣는다.
고를 수 있는 값은 정해진 것만 (사용자 결정 12-22):
  결과 칸 : OK / ✓ (또는 비움)
  체크 칸 : 양식에 있는 체크 항목 (정상·장애, Active, Standby …)
  값·날짜 : 출력에서 계산한 값 하나 (또는 비움)
  Remark  : 승인 화면에서는 다루지 않음 (직접 입력 금지)

분류
  auto   : 이상 없이 자동으로 정한 값 → '정상 항목 모두 승인' 대상
  check  : 이상·판단 필요 → 하나씩 확인 후 승인 (test 명령 결과가 모두 PASS 면 OK 를 골라 둠)
  manual : 자동 수집 대상이 아닌 칸(육안 점검 등) → 작업자가 직접 골라 승인
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import cti as cti_fill
from . import vtm as vtm_fill
from .fields import Field, STATUS_CHOICES
from .fill import ITEM_RULES, MARKS, evaluate, rule_rows
from .guard import guarded_write
from .planner import ReportPlan
from .xlsx import Rich

AUTO, CHECK, MANUAL = "auto", "check", "manual"
CATEGORY_KO = {AUTO: "자동", CHECK: "확인필요", MANUAL: "수동"}


@dataclass
class Proposal:
    sheet: str
    coord: str
    kind: str
    label: str
    category: str
    choices: list[str]  # 화면에 보일 고를 수 있는 값 (정해진 것만)
    choice: str | None = None  # 지금 고른 값 (None = 비움)
    approved: bool = False
    evidence: list[str] = field(default_factory=list)
    values: dict[str, object] = field(default_factory=dict)  # 보일 값 → 실제로 쓸 값
    has_output: bool = False  # 수동 칸인데 같은 이름의 출력 파일이 있음 (근거에 원본)

    def select(self, choice: str | None) -> None:
        if choice is not None and choice not in self.choices:
            raise ValueError(f"{self.sheet}!{self.coord}: 고를 수 없는 값 {choice!r}")
        self.choice = choice

    @property
    def write_value(self):
        if not self.approved or self.choice is None:
            return None
        return self.values.get(self.choice, self.choice)


def _shown(v) -> str:
    text = re.sub(r"<[^>]+>", "", str(v)).replace(cti_fill.CHECKED_BOX, "☑").replace(cti_fill.EMPTY_BOX, "☐")
    return " ".join(text.split())


def _serial_date(serial: int) -> str:
    import datetime as dt

    return (dt.date(1899, 12, 30) + dt.timedelta(days=serial)).isoformat()


def _check_words(text: str) -> list[str]:
    return [w for w in re.findall(r"¨\s*([^\s¨:\[]+)", text)]


def _coord_re(coord: str) -> re.Pattern:
    return re.compile(r"(?<![A-Z0-9])%s(?![0-9])" % coord)


_CMD_IN_CELL = re.compile(r"#\s*([A-Za-z][\w-]*(?:\s+[\w-]+)*)")
RAW_LINES = 15
_TYPOS = {"singnaling-group": "signaling-group"}  # 양식의 오타 → 실제 명령


def file_stem(command: str) -> str:
    """'display errors' → 'display_errors' (자동 수집 파일 이름 규칙과 같음)."""
    return re.sub(r"[^A-Za-z0-9]+", "_", command.strip()).strip("_").lower()


def commend_commands(text: str) -> list[str]:
    """'#test singnaling-group N, #status trunk-group N' → ['test signaling-group', 'status trunk-group']."""
    out = []
    for m in _CMD_IN_CELL.finditer(text or ""):
        words = [_TYPOS.get(w.lower(), w) for w in m.group(1).split() if not re.fullmatch(r"N|\d+|all|primary|-", w, re.I)]
        if len(words) >= 2:
            out.append(" ".join(words))
    return out


def files_for(command: str, texts: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """명령 이름과 같은 파일(접두어 일치)."""
    stem = file_stem(command)
    out = []
    for name, text in texts:
        base = file_stem(re.sub(r"\.(txt|log)$", "", name, flags=re.I))
        base = base[len("shell_"):] if base.startswith("shell_") else base  # 자동 수집 셸 명령 파일
        if base == stem or base.startswith(stem + "_"):
            out.append((name, text))
    return out


def raw_evidence(commands: list[str], texts: list[tuple[str, str]]) -> list[str]:
    """명령 이름과 같은 파일의 원본 앞부분."""
    from ..cm_sat.preprocess import clean_lines

    out: list[str] = []
    for cmd in commands:
        for name, text in files_for(cmd, texts):
            lines = [ln for ln in clean_lines(text) if ln.strip()]
            out.append(f"── 원본 출력 {name} (자동 판정 없음, 직접 확인) ──")
            out += lines[:RAW_LINES]
            if len(lines) > RAW_LINES:
                out.append(f"… ({len(lines) - RAW_LINES}줄 더)")
    return out


def test_evidence(commands: list[str], texts: list[tuple[str, str]]) -> tuple[bool, list[str]] | None:
    """`test …` 명령 파일의 시험 결과 → (모두 PASS, 요약). 읽을 시험 결과가 없으면 None.

    화면 형식은 test license 실출력(12-23)과 같다고 보고 읽는다. ASA 파일에는 명령 줄이 없어 파일 이름으로 행을 찾는다."""
    from ..cm_sat.parsers import testresults
    from ..cm_sat.preprocess import split_sections

    passed, out = True, []
    for cmd in (c for c in commands if c.lower().startswith("test ")):
        for name, text in files_for(cmd, texts):
            results = [testresults.parse(s.lines) for s in split_sections(text) if s.command == "test results"]
            records = [r for pr in results for r in pr.records]
            unread = sum(len(pr.unparsed) for pr in results)
            if not records:
                continue
            bad = [r for r in records if r["result"].upper() != "PASS"]
            passed = passed and not bad and not unread
            out.append(f"{name}: 시험 {len(records)}건 " + ("모두 PASS" if not bad else f"중 {len(bad)}건 PASS 아님"))
            out += [f"  {r['port'] + ' ' if r['port'] else ''}{r['mtce']} {r['test_no']} {r['result']}"
                    + (f" (Error Code {r['error_code']})" if r["error_code"] else "") for r in bad]
            if unread:
                out.append(f"  읽지 못한 줄 {unread}개 (원본 확인)")
    if not out:
        return None
    others = [c for c in commands if not c.lower().startswith("test ")]
    if others:
        out.append("이 행의 다른 명령은 따로 확인: " + ", ".join(others))
    return passed, out


def _main_evidence(plan: ReportPlan) -> dict[int, tuple[list[str], bool, bool]]:
    """점검내역 행 → (근거, 데이터 있음, 이상 있음)."""
    cells = plan.cells[plan.layout.sheet]
    out: dict[int, tuple[list[str], bool, bool]] = {}
    for rule in ITEM_RULES:
        rows = rule_rows(cells, rule, plan.layout)
        if not rows:
            continue
        if rule.key == "capacity":
            continue  # 값 칸: 칸 주소가 들어간 확인 사항으로 근거를 붙임
        res = evaluate(plan.result, rule, "OK", plan.g450_texts, plan.ntp_texts) if plan.result is not None else None
        if res is None:
            continue
        ev = list(res.warnings) + ([res.remark] if res.remark else [])
        issue = res.status is None or bool(res.warnings)
        for r in rows:
            out[r] = (ev, True, issue)
    return out


def build(plan: ReportPlan, fields: list[Field], mark: str = "OK") -> list[Proposal]:
    """입력 가능한 칸마다 제안 하나 (Remark 칸 제외)."""
    main_ev = _main_evidence(plan)
    vtm_sug = (vtm_fill.suggest(plan.cells.get(plan.vtm_sheet, {}), plan.vtm_texts)
               if plan.vtm_sheet and plan.vtm_texts else {})
    status_choices = [mark] + [c for c in STATUS_CHOICES if c != mark]
    out: list[Proposal] = []
    for f in fields:
        if f.kind == "remark":
            continue
        planned = plan.by_sheet.get(f.sheet, {}).get(f.coord)
        warn_ev = [w for w in plan.warnings if _coord_re(f.coord).search(w)
                   and (f.sheet == plan.layout.sheet) == (not w.startswith(("[cti]", "[녹취]")))
                   and (not w.startswith("[cti]") or f.sheet == plan.cti_sheet)
                   and (not w.startswith("[녹취]") or f.sheet == plan.vtm_sheet)]
        warn_ev = [re.sub(r"^\[[^\]]+\]\s*", "", w) for w in warn_ev]
        p = Proposal(f.sheet, f.coord, f.kind, f.label, MANUAL, [], evidence=list(warn_ev))
        if f.kind == "status":
            p.choices = list(status_choices)
            row = int(re.sub(r"\D", "", f.coord))
            if f.sheet == plan.layout.sheet and row in main_ev:
                ev, has, issue = main_ev[row]
                p.evidence = ev + p.evidence
                p.category = CHECK if issue else AUTO
                p.choice = planned if planned in p.choices else (None if issue else mark)
            elif f.sheet == plan.vtm_sheet and f.coord in vtm_sug:
                val, ev, judge = vtm_sug[f.coord]
                p.evidence = list(ev)  # 출력 요약 경고('칸은 비워 둠')는 승인 화면에선 뺌
                p.category = CHECK if judge else AUTO
                p.choice = mark if val else None
            elif planned is not None and planned in p.choices:
                p.category, p.choice = AUTO, planned
        elif f.kind in ("value", "date"):
            if planned is not None:
                shown = _serial_date(planned) if f.kind == "date" and isinstance(planned, int) else _shown(planned)
                p.choices, p.values, p.choice = [shown], {shown: planned}, shown
                p.category = CHECK if p.evidence else AUTO
                if f.kind == "value" and not p.evidence:
                    p.evidence.append("출력에서 계산한 값")
            elif p.evidence:
                p.category = CHECK
        elif f.kind == "check":
            rich = plan.rich.get(f.sheet, {}).get(f.coord)
            words = _check_words(f.template_text)
            for w in words:
                if rich and (x := cti_fill._checked(rich, w)) is not None:
                    p.choices.append(w)
                    p.values[w] = Rich(x)
            if isinstance(planned, str) and planned:
                got = next((w for w in words if re.search(cti_fill.CHECKED_BOX + r"\s*(</t></r><r>.*?)?" + re.escape(w),
                                                            str(planned), re.S)), None)
                if got:
                    p.values[got] = planned  # IP 등 계산 값이 들어간 제안 그대로
                    p.choice = got
                    if got not in p.choices:
                        p.choices.append(got)
                    p.category = CHECK if p.evidence else AUTO
                    if _shown(planned) != got:
                        p.evidence.append(f"넣을 값: {_shown(planned)}")
            elif p.evidence:
                p.category = CHECK
        if p.category == MANUAL and f.sheet == plan.layout.sheet and f.kind == "status":
            cmd_cell = plan.cells[f.sheet].get(f"{plan.layout.command_col}{re.sub(r'[A-Z]', '', f.coord)}", "")
            commands = commend_commands(cmd_cell)
            raw = raw_evidence(commands, [t for t in plan.texts if t not in plan.ntp_texts])
            if raw:
                p.evidence = raw + p.evidence
                p.has_output = True
            if tests := test_evidence(commands, plan.texts):
                # PASS 를 정상으로 보는 기준은 test license 만 사용자 확인(12-23) → 일괄 승인에 넣지 않고 하나씩 승인
                p.category = CHECK
                p.choice = mark if tests[0] else None
                p.evidence = tests[1] + p.evidence
        if p.category == MANUAL and not p.evidence:
            p.evidence = ["자동 수집 출력이 없는 칸: 현장에서 확인 후 직접 골라 승인"]
        out.append(p)
    return out


def approve_auto(props: list[Proposal]) -> int:
    """'정상 항목 모두 승인': 자동(이상 없음) 칸 중 값이 있는 것."""
    n = 0
    for p in props:
        if p.category == AUTO and p.choice is not None and not p.approved:
            p.approved = True
            n += 1
    return n


def approved_updates(props: list[Proposal]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for p in props:
        v = p.write_value
        if v is not None:
            out.setdefault(p.sheet, {})[p.coord] = v
    return out


def write(template: str, out: str, props: list[Proposal], allowed: dict[str, set[str]]) -> int:
    """승인한 칸만 양식 보호를 거쳐 새 파일로. 쓴 칸 수."""
    updates = approved_updates(props)
    dropped = guarded_write(template, out, updates, allowed)
    return sum(len(v) for v in updates.values()) - len(dropped)


__all__ = ["Proposal", "build", "approve_auto", "approved_updates", "write", "CATEGORY_KO", "MARKS"]
