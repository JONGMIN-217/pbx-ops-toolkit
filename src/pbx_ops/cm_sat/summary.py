"""점검 항목별 요약 (정상인 항목도 한 줄씩).

정기점검은 이상이 드물어서 '무엇을 봤고 이상 없었는지'가 이상 표만큼 중요하다 (사용자 확인 2026-12-09).
상태 표시는 보고서 기준대로 '정상' 대신 OK, 이상이 있으면 '확인필요'.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .analyzer import AnalysisResult
from .models import Severity

OK = "OK"
CHECK = "확인필요"

ITEM_NAMES = {
    "list station": "내선",
    "display alarms": "알람",
    "status trunk": "트렁크",
    "list registered-ip-stations": "IP 단말 등록",
    "display holiday-table": "공휴일 테이블",
    "list trunk-group": "트렁크 그룹",
    "status media-gateways": "게이트웨이",
}


@dataclass
class ItemSummary:
    command: str
    item: str
    status: str  # OK | 확인필요
    count: int  # 확인한 레코드 수
    issues: int  # 주의 이상 건수 (알람은 미해결 MAJOR 수)
    detail: str

    def as_dict(self) -> dict:
        return asdict(self)


def _issue_count(result: AnalysisResult, command: str) -> int:
    n = sum(1 for f in result.findings if f.command == command and f.severity >= Severity.NOTICE)
    if command == "list station":  # 내선 ↔ 등록 교차 점검은 내선 항목에 포함
        n += sum(1 for f in result.findings if f.command == "교차 점검" and f.severity >= Severity.NOTICE)
    return n


def detail(command: str, records: list[dict], meta: dict | None = None) -> str:
    """항목별 한 줄 요약 (보고서 Remark 와 같은 문구)."""
    if command == "list station":
        ip = sum(1 for r in records if r.get("port", "").startswith("S"))
        no_port = sum(1 for r in records if r.get("port") == "X")
        return f"내선 {len(records)}개 (IP {ip}" + (f", 포트 미할당 {no_port}" if no_port else "") + ")"
    if command == "status trunk":
        bad = [r for r in records if not r.get("state", "").lower().startswith("in-service")]
        if not bad:
            return f"멤버 {len(records)}개 모두 in-service"
        counts: dict[str, int] = {}
        for r in bad:
            counts[r["state"]] = counts.get(r["state"], 0) + 1
        return f"멤버 {len(records)}개 중 비정상 {len(bad)} (" + ", ".join(f"{k} {v}" for k, v in counts.items()) + ")"
    if command == "display alarms":
        active = [r for r in records if r.get("active")]
        major = [r for r in active if r.get("type") == "MAJOR"]
        if not active:
            return "미해결 알람 없음"
        parts = []
        if major:
            parts.append(f"MAJOR {len(major)}건 (현장 조치: " + ", ".join(sorted({r.get('maint', '') for r in major})) + ")")
        if len(active) > len(major):
            parts.append(f"MAJOR 외 {len(active) - len(major)}건 (보고 대상 아님)")
        return ", ".join(parts)
    if command == "list registered-ip-stations":
        return f"등록 단말 {len(records)}개"
    if command == "list trunk-group":
        kinds: dict[str, int] = {}
        for r in records:
            kinds[r["type"]] = kinds.get(r["type"], 0) + 1
        text = f"트렁크 그룹 {len(records)}개 (" + ", ".join(f"{k} {n}" for k, n in kinds.items()) + ")"
        empty = sum(1 for r in records if r["members"] == 0)
        return text + (f", 멤버 0개 그룹 {empty} (참고)" if empty else "")
    if command == "status media-gateways":
        meta = meta or {}
        up = sum(1 for r in records if r["link"] == "up")
        text = f"게이트웨이 {len(records)}대 (링크 up {up}" + (f", down {len(records) - up}" if up < len(records) else "") + ")"
        mj = sum(r["major"] for r in records)
        other = sum(r["minor"] + r["warning"] for r in records)
        if mj:
            text += f", MAJOR 알람 {mj}건 (현장 조치)"
        if other:
            text += f", MAJOR 외 알람 {other}건 (보고 대상 아님)"
        busy = [f"{label} {meta[k]}" for k, label in (("busy_trunks", "트렁크"), ("busy_stations", "내선")) if meta.get(k)]
        if busy:
            text += ", busy-out " + "·".join(busy) + " (참고)"
        return text
    if command == "display holiday-table":
        used = sum(len(r.get("entries", [])) for r in records)
        return f"테이블 {len(records)}개, 입력 {used}줄"
    return f"{len(records)}건"


def item_summaries(result: AnalysisResult, extra: list[ItemSummary] | tuple = ()) -> list[ItemSummary]:
    """extra: SAT 밖 항목(수집기의 인증서 등)을 뒤에 붙인다."""
    out = []
    for command, parsed in result.parsed.items():
        recs = parsed.records
        if command == "display alarms":
            # MAJOR 외 알람은 보고 대상 아님. MAJOR 는 현장 조치 대상이라 확인필요로만 표시
            issues = sum(1 for r in recs if r.get("active") and r.get("type") == "MAJOR")
        else:
            issues = _issue_count(result, command)
        if not recs:  # 출력은 있는데 한 줄도 해석 못 함 → OK 로 보이면 안 됨
            out.append(ItemSummary(command, ITEM_NAMES.get(command, command), CHECK, 0, 0,
                                   f"해석한 항목 없음 (해석 못 한 줄 {len(parsed.unparsed)}개, 출력 형식 확인)"))
            continue
        out.append(ItemSummary(command, ITEM_NAMES.get(command, command), CHECK if issues else OK,
                               len(recs), issues, detail(command, recs, parsed.meta)))
    return out + list(extra)
