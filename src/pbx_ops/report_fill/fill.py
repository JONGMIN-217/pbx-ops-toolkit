"""분석 결과 → 점검 보고서 칸 값.

양식마다 행 위치가 달라도 동작하도록, 'Commend(명령)' 열의 글자로 행을 찾는다.
예) Commend 칸에 '#display alarms' 가 있는 행의 Status/Remark 를 채운다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..cm_sat.analyzer import AnalysisResult
from ..cm_sat.models import Severity
from ..cm_sat.parsers import aesvcs, systime
from ..cm_sat.rules import alarm_summary
from ..cm_sat.summary import detail
from ..cm_sat.trunk_groups import SIP, GroupState, coverage
from ..linux import chrony
from .xlsx import col_index


G450_SOURCE = "g450"  # SAT 가 아닌 G450 CLI 출력(show system/mgc/faults)
NTP_SOURCE = "chronyc"  # 셸 출력(chronyc sources -v)


@dataclass
class ItemRule:
    key: str
    command_pattern: re.Pattern  # Commend 열에서 찾을 글자
    source: str  # 분석기 명령 키
    alt_source: str | None = None  # source 출력이 없을 때 대신 쓸 명령


ITEM_RULES = [
    ItemRule("alarms", re.compile(r"display\s+alarms", re.I), "display alarms"),
    ItemRule("station", re.compile(r"status\s+station", re.I), "list station"),
    ItemRule("trunk", re.compile(r"list\s+trunk-group", re.I), "status trunk", "list trunk-group"),  # 시그널링 그룹 행(#test signaling-group)과 구분
    # SM Link 행 '#test singnaling-group N, #status trunk-group N'(양식 오타 포함): SIP 트렁크가 모두 in-service 면 OK (사용자 12-28)
    ItemRule("sm_link", re.compile(r"test\s+si\w*aling-group", re.I), "status trunk"),
    # AES·CTI Link 행 '#test aes link N'·'#test cti-link N': test 대신 status aes 3개로 연결 확인 (사용자 12-28)
    ItemRule("aes_link", re.compile(r"(test|status)\s+aes\w*\s+link", re.I), aesvcs.LINK),
    ItemRule("cti_link", re.compile(r"(test|status)\s+(aes\w*\s+)?cti", re.I), aesvcs.CTI),
    ItemRule("time", re.compile(r"display\s+time\b", re.I), systime.TIME),
    # 저장은 조회가 아니라 자동 수집하지 않는다. 작업자가 저장한 결과 파일이 있을 때만 판정
    ItemRule("save", re.compile(r"save\s+translation", re.I), systime.SAVE),
    # Media Gateway (G450) 연결 상태: '#list media-gateway, #test media-gateway N' 행
    ItemRule("media_gw", re.compile(r"list\s+media-gateway", re.I), "status media-gateways"),
    # Media Gateway (G450) 상태: '#show faults' 행 (양식에 'faluts' 로 오타가 있어도 찾음). G450 CLI 출력에서 판정
    ItemRule("g450", re.compile(r"show\s+fa\w*ts", re.I), G450_SOURCE),
    ItemRule("health", re.compile(r"status\s+health", re.I), "status health"),
    ItemRule("software", re.compile(r"list\s+configuration\s+software", re.I), "list configuration software"),
    # License 3행 (Commend 가 모두 '#display capacity', 설명 칸으로 구분). Status 칸의 U( ) A( ) Limited( ) 를 채운다
    ItemRule("capacity", re.compile(r"display\s+capacity", re.I), "display capacity"),
    # '#test license' 행: test 결과 화면의 LIC-ERR 시험이 PASS 면 OK (정상 화면 사용자 12-23)
    ItemRule("license", re.compile(r"test\s+license", re.I), "test results"),
    # '#display errors'·'#list history' 행: 알람에 이상(미해결 MAJOR)이 없으면 OK (사용자 12-23)
    ItemRule("errors", re.compile(r"display\s+errors", re.I), "display alarms"),
    ItemRule("history", re.compile(r"list\s+history", re.I), "display alarms"),
    # '#chronyc sources -v' 는 CM 행과 파일 서버 행이 있어 항목 글자로 구분 (rule_rows)
    ItemRule("ntp", re.compile(r"chronyc\s+sources", re.I), NTP_SOURCE),
    ItemRule("ntp_file", re.compile(r"chronyc\s+sources", re.I), NTP_SOURCE),
    # System Occupancy 행은 채우지 않음 (사용자 12-21: 점유율은 패스). 정기점검 탭 요약만
]


@dataclass
class Layout:
    """시트 열 배치. 기본값은 정기점검 양식(점검내역 시트) 기준."""

    sheet: str = "점검내역"
    item_col: str = "D"
    desc_col: str = "E"
    command_col: str = "F"
    status_col: str = "G"
    remark_col: str = "H"


def rule_rows(cells: dict[str, str], rule: ItemRule, layout: Layout) -> list[int]:
    """Commend 열 글자가 규칙과 맞는 행. NTP 는 항목·설명 칸으로 CM 행과 파일 서버 행을 나눈다."""
    rows = [int(c[len(layout.command_col):]) for c, v in cells.items()
            if re.fullmatch(layout.command_col + r"\d+", c) and rule.command_pattern.search(v)]
    if rule.source == NTP_SOURCE:
        def file_row(r: int) -> bool:
            return chrony.is_file_server(cells.get(f"{layout.item_col}{r}", "") + " " + cells.get(f"{layout.desc_col}{r}", ""))

        rows = [r for r in rows if file_row(r) == (rule.key == "ntp_file")]
    return rows


def _issues(result: AnalysisResult, command: str) -> list:
    return [f for f in result.findings if f.command == command and f.severity >= Severity.NOTICE]


MARKS = {"ok": "OK", "check": "✓"}


@dataclass
class ItemResult:
    key: str
    status: str | None  # 칸에 넣을 표시 (None 이면 비워 둠)
    remark: str  # --remark 일 때만 넣는 요약
    warnings: list[str]  # 화면에만 보여 줄 확인 사항 (보고서에는 안 씀)


def evaluate_g450(texts: list[str], mark: str = "OK") -> ItemResult | None:
    """G450 출력(여러 대 가능) → '#show faults' 행. 한 대라도 확인필요면 칸을 비워 둔다."""
    from ..g450 import show as g450_show

    rows = [g450_show.item_summary(t) for t in texts]
    if not rows:
        return None
    bad = [r for r in rows if r.issues]
    warns = [f"{r.item}: {r.detail}" for r in bad]
    remark = " / ".join(f"{r.item}: {r.detail}" for r in rows)
    return ItemResult("g450", None if bad else mark, remark, warns)


def evaluate_ntp(key: str, texts: list[tuple[str, str]], mark: str = "OK") -> ItemResult | None:
    """chronyc 출력 → NTP 행. 파일 이름에 file_server(파일서버)가 있으면 파일 서버, 아니면 CM 출력으로 본다."""
    found = [(n, *chrony.judge(t)) for n, t in texts if chrony.is_file_server(n) == (key == "ntp_file")]
    if not found:
        return None
    warns = [f"{n}: {d}" for n, ok, d in found if not ok]
    remark = " / ".join(f"{n}: {d}" for n, ok, d in found if ok)
    return ItemResult(key, None if warns else mark, remark, warns)


def evaluate_sm_link(groups: list[GroupState] | None, mark: str = "OK") -> ItemResult | None:
    """SIP 트렁크 그룹 상태 → SM Link 행. 일부 그룹만 확인했으면 비워 두고 확인 사항으로 알린다."""
    if groups is None:
        return ItemResult("sm_link", None, "", ["list trunk-group 출력이 없어 SIP 그룹을 구분하지 못함"])
    sip = [g for g in groups if g.type == SIP]
    if not any(g.checked for g in sip):
        return None
    wrong = [g for g in sip if g.bad or 0 < g.seen < g.expected]
    warns = [f"SIP 트렁크 그룹 {g.label}: {g.text()}" for g in wrong]
    if left := coverage(sip):
        warns.append(f"SIP {left}")
    remark = " / ".join(f"SIP 트렁크 그룹 {g.label}: {g.text()}" for g in sip if g.checked and g not in wrong)
    return ItemResult("sm_link", None if warns else mark, remark, warns)


def evaluate_aes_link(result: AnalysisResult, mark: str = "OK") -> ItemResult | None:
    """AES Link 행. 끊긴 AES 는 link 목록에서 빠지므로 세 명령을 모두 보고, 이상이 하나도 없을 때만 표시한다."""
    got = {c: result.parsed[c] for c in aesvcs.COMMANDS if c in result.parsed}
    if aesvcs.LINK not in got and aesvcs.INTERFACE not in got:
        return None
    warns = [f"{c} 결과가 없어 연결을 모두 확인하지 못함" for c in aesvcs.COMMANDS if c not in got]
    for c, p in got.items():
        if p.unparsed:
            warns.append(f"{c}: 해석 못 한 줄 {len(p.unparsed)}개, 원문 확인")
        elif not p.records and c != aesvcs.CTI:  # CTI 링크 없이 쓰는 AES 도 있음
            warns.append(f"{c}: 연결이 하나도 없음")
        warns += [f"{f.target} {f.item}={f.value}: {f.reason}" for f in _issues(result, c)]
    remark = " / ".join(detail(c, p.records, p.meta) for c, p in got.items() if p.records)
    return ItemResult("aes_link", None if warns else mark, remark, warns)


def evaluate(result: AnalysisResult, rule: ItemRule, mark: str = "OK",
             g450_texts: list[str] | None = None,
             ntp_texts: list[tuple[str, str]] | None = None) -> ItemResult | None:
    """항목 판정. 해당 명령 출력이 없으면 None (칸을 건드리지 않음).

    현장 기준 (2026-12-09 확인)
    - 알람: MAJOR 아닌 알람은 보고하지 않음. MAJOR 도 현장에서 해결하고 보고서에는 기재 안 함
      → MAJOR 가 남아 있으면 칸을 비우고 화면에 경고, 해결 후 다시 수집하면 표시(mark)
    - 확인한 정상만 표시한다 (사용자 2026-12-28): 못 읽은 줄이 있거나 일부 그룹만 확인했으면 비워 둔다
    - 그 외: 이상 없으면 표시(mark), 이상이 있으면 칸을 비워 두고 화면에 확인 사항 출력
    - '정상' 같은 글자 대신 OK 또는 체크 표시만 씀
    """
    if rule.source == G450_SOURCE:
        return evaluate_g450(list(g450_texts or []), mark)
    if rule.source == NTP_SOURCE:
        return evaluate_ntp(rule.key, list(ntp_texts or []), mark)
    if rule.key == "aes_link":
        return evaluate_aes_link(result, mark)
    source = rule.source
    if source not in result.parsed and rule.alt_source in result.parsed:
        # 예: status trunk 없이 list trunk-group 만 있음 → 상태를 알 수 없어 표시하지 않는다
        return ItemResult(rule.key, None, "", [f"{source} 결과가 없어 정상인지 확인하지 못함 ({rule.alt_source} 만 있음)"])
    parsed = result.parsed.get(source)
    if parsed is None:
        return None

    if parsed.unparsed or not parsed.records:
        why = f"해석 못 한 줄 {len(parsed.unparsed)}개" if parsed.unparsed else "읽은 항목 없음"
        return ItemResult(rule.key, None, "", [f"{source}: {why} → 비워 둠, 원문 확인"])

    if rule.key == "alarms":
        major = [r for r in parsed.records if r["active"] and r["type"] == "MAJOR"]
        warns = [f"MAJOR 알람 {r['maint']} @ {r['port'] or '-'} (발생 {r['alarmed']}): 비워 둠, 현장에서 해결 후 다시 수집" for r in major]
        active = [r for r in parsed.records if r["active"]]
        remark = f"미해결 {len(active)}건: {alarm_summary(parsed.records)}" if active else ""
        return ItemResult(rule.key, None if major else mark, remark, warns)

    if rule.key in ("errors", "history"):
        major = [r for r in parsed.records if r["active"] and r["type"] == "MAJOR"]
        if major:
            warns = [f"미해결 MAJOR 알람 {len(major)}건이 있어 비워 둠 (알람 기준, 사용자 12-23)"]
            return ItemResult(rule.key, None, "", warns)
        return ItemResult(rule.key, mark, "알람 이상 없음 → OK (display alarms 기준, 사용자 12-23)", [])

    if rule.key == "license":
        from ..cm_sat.parsers.testresults import license_records

        lic = license_records(parsed.records)
        if not lic:
            return None  # 다른 test 명령(test aes link 등) 결과만 있음
        bad = [r for r in lic if r["result"].upper() != "PASS"]
        text = ", ".join(f"{r['mtce']} {r['test_no']} {r['result']}" for r in lic)
        if bad:
            return ItemResult(rule.key, None, text, [f"test license 결과 PASS 아님: {text}"])
        return ItemResult(rule.key, mark, text, [])

    if rule.key == "sm_link":
        return evaluate_sm_link(parsed.meta.get("groups"), mark)

    issues = _issues(result, source)
    if rule.key == "station":
        issues += [f for f in result.findings if f.command == "교차 점검"]
    warns = [f"{f.target} {f.item}={f.value}: {f.reason}" for f in issues]
    if source == "status trunk" and (left := coverage(parsed.meta.get("groups", []))):
        warns.append(f"트렁크 {left}")

        issues = issues or [left]

    remark = detail(source, parsed.records, parsed.meta) if rule.key in ("station", "trunk", "media_gw", "health", "software", "cti_link", "time", "save") else ""
    return ItemResult(rule.key, None if issues else mark, remark, warns)


_U = re.compile(r"(?<![A-Za-z])U\s*\([^)]*\)")
_A = re.compile(r"(?<![A-Za-z])A\s*\([^)]*\)")
_LIMIT = re.compile(r"Limited\s*\(([^)]*)\)")


def capacity_cell(current: str, used: int, avail: int | None, limit: int | None) -> tuple[str | None, str | None]:
    """License 행 Status 칸 글자. 양식의 'U (   ) A (   ) Limited ( 6000 )' 틀을 유지하고 값만 넣는다.

    반환 (새 글자, 경고). U 칸에 이미 숫자가 있으면 (None, None) → 건드리지 않음."""
    a = "-" if avail is None else str(avail)
    lim = "-" if limit is None else str(limit)
    cur = current or ""
    m = _U.search(cur)
    if m and re.search(r"\d", m.group(0)):
        return None, None
    warn = None
    lm = _LIMIT.search(cur)
    if lm and lm.group(1).strip() and lm.group(1).strip() != lim:
        warn = f"양식의 Limited({lm.group(1).strip()})와 실제 한도({lim})가 달라 실제 값으로 바꿈"
    if not m:
        return f"  U (  {used}  )   A (  {a}  )   Limited (  {lim}  )", warn
    text = _U.sub(f"U (  {used}  )", cur, count=1)
    text = _A.sub(f"A (  {a}  )", text, count=1)
    text = _LIMIT.sub(f"Limited (  {lim}  )", text, count=1) if lm else text + f"   Limited (  {lim}  )"
    return text, warn


def _plan_capacity(cells: dict[str, str], rows: list[int], result: AnalysisResult, layout: Layout,
                   updates: dict[str, str], warnings: list[str]) -> None:
    from ..cm_sat.parsers.capacity import find
    from ..cm_sat.summary import CAPACITY_KEYS

    parsed = result.parsed.get("display capacity")
    if parsed is None:
        return
    for f in _issues(result, "display capacity"):
        warnings.append(f"[capacity] {f.target} {f.item}={f.value}: {f.reason}")
    for row in rows:
        desc = cells.get(f"{layout.desc_col}{row}", "").lower()
        key = next((k for k in CAPACITY_KEYS if k[0] in desc), None)
        if key is None:
            warnings.append(f"[capacity] {layout.desc_col}{row} 설명('{desc.strip()}')에 맞는 용량 항목을 몰라 비워 둠")
            continue
        r = find(parsed.records, key[3], key[2])
        if r is None or r["used"] is None:
            warnings.append(f"[capacity] display capacity 출력에 '{key[3]}' 줄이 없어 {layout.status_col}{row} 비워 둠")
            continue
        coord = f"{layout.status_col}{row}"
        text, warn = capacity_cell(cells.get(coord, ""), r["used"], r["available"], r["limit"])
        if text:
            updates[coord] = text
        if warn:
            warnings.append(f"[capacity] {coord} {warn}")


def plan_updates(cells: dict[str, str], result: AnalysisResult, layout: Layout,
                 mark: str = "OK", with_remark: bool = False,
                 g450_texts: list[str] | None = None,
                 ntp_texts: list[tuple[str, str]] | None = None) -> tuple[dict[str, str], list[str]]:
    """바꿀 셀 목록과 화면용 확인 사항. 이미 값이 있는 칸은 건드리지 않는다.

    g450_texts: G450 CLI 출력(show system/mgc/faults) 텍스트들. '#show faults' 행 판정에 씀.
    ntp_texts: chronyc 출력 (파일 이름, 내용)들. NTP 행 판정에 씀."""
    rows_by_rule = {rule.key: rule_rows(cells, rule, layout) for rule in ITEM_RULES}
    updates: dict[str, str] = {}
    warnings: list[str] = []
    for rule in ITEM_RULES:
        if rule.key == "capacity":
            _plan_capacity(cells, rows_by_rule.get(rule.key, []), result, layout, updates, warnings)
            continue
        res = evaluate(result, rule, mark, g450_texts, ntp_texts)
        if res is None:
            continue
        rows = rows_by_rule.get(rule.key, [])
        warnings += [f"[{rule.key}] {w}" for w in res.warnings]
        if res.status is None and rows:
            warnings.append(f"[{rule.key}] 이상 항목이 있어 {', '.join(layout.status_col + str(r) for r in rows)} 칸은 비워 둠")
        for row in rows:
            pairs = [(layout.status_col, res.status)]
            if with_remark and res.remark and rule.key not in ("alarms", "errors", "history"):
                pairs.append((layout.remark_col, res.remark))
            for col, text in pairs:
                coord = f"{col}{row}"
                if text and not cells.get(coord, "").strip():
                    updates[coord] = text
    return updates, warnings


def header_value_cells(cells: dict[str, str], label: str) -> list[str]:
    """'점검 일자' 같은 머리글 칸 바로 아래 칸 주소."""
    out = []
    for coord, val in cells.items():
        if val.strip() == label:
            col = re.match(r"[A-Z]+", coord).group(0)
            out.append(f"{col}{int(coord[len(col):]) + 1}")
    return out


# ---------------------------------------------------------------- 표지 확인일자
COVER_SHEET = "표지"
COVER_LABEL = "확인일자"


def excel_serial(value: str) -> int | None:
    """'2026-12-17' / '2026.12.17' / '2026/12/17' → 엑셀 날짜 일련번호. 모르는 형식은 None."""
    import datetime as dt

    m = re.match(r"^\s*(\d{4})[-./](\d{1,2})[-./](\d{1,2})\.?\s*$", value or "")
    if not m:
        return None
    try:
        d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None
    return (d - dt.date(1899, 12, 30)).days


def cover_date_updates(raw: dict[str, tuple[str | None, str]], labels: dict[str, str], serial: int) -> dict[str, int]:
    """표지 '확인일자' 줄에서 이미 날짜(숫자)가 들어 있는 칸만 새 날짜로 바꾼다.

    양식에는 지난 점검 날짜가 남아 있다. 비어 있는 칸(고객 확인자가 직접 쓰는 칸 등)은 건드리지 않는다."""
    out: dict[str, int] = {}
    for coord, text in labels.items():
        if text.replace(" ", "") != COVER_LABEL:
            continue
        col = re.match(r"[A-Z]+", coord).group(0)
        row = coord[len(col):]
        for c, (t, v) in raw.items():
            m = re.match(r"([A-Z]+)(\d+)$", c)
            if m.group(2) != row or col_index(m.group(1)) <= col_index(col):
                continue
            if t in (None, "n") and re.fullmatch(r"\d+(\.\d+)?", v):
                out[c] = serial
    return out
