"""점검 항목별 요약 (정상인 항목도 한 줄씩).

정기점검은 이상이 드물어서 '무엇을 봤고 이상 없었는지'가 이상 표만큼 중요하다 (사용자 확인 2026-12-09).
상태 표시는 보고서 기준대로 '정상' 대신 OK, 이상이 있으면 '확인필요'.
OK 는 결과를 모두 읽고 정상임을 확인한 항목에만 쓴다 (사용자 2026-12-28).
일부라도 못 읽었으면 '확인필요', 정상 기준이 없는 명령은 '판정 안 함'.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .analyzer import AnalysisResult
from .models import Severity
from .trunk_groups import coverage

OK = "OK"
CHECK = "확인필요"
UNJUDGED = "판정 안 함"
NO_CRITERIA = ("list trunk-group", "display holiday-table")  # 설정 내용만 나오는 명령: 정상 기준이 없음

ITEM_NAMES = {
    "list station": "내선",
    "display alarms": "알람",
    "status trunk": "트렁크",
    "list registered-ip-stations": "IP 단말 등록",
    "display holiday-table": "공휴일 테이블",
    "list trunk-group": "트렁크 그룹",
    "status media-gateways": "게이트웨이",
    "display capacity": "용량·라이선스",
    "status health": "시스템 상태",
    "list configuration software": "소프트웨어 버전",
    "list measurements occupancy summary": "시스템 점유율",
    "test results": "시험 결과(test)",
    "status aes link": "AES 링크",
    "status aes cti": "CTI 링크",
    "status aes interface": "AES 인터페이스",
    "display time": "서버 시각",
    "save translation": "번역 저장",
}

# display capacity 에서 보고서 License 행과 화면 요약에 쓰는 줄 (보고서 설명 칸 글자, section, 이름)
CAPACITY_KEYS = [
    ("license station", "라이선스 스테이션", "TOTAL LICENSED CAPACITY", "Station Capacity"),
    ("ip stations", "IP Stations", "CONCURRENT USAGE COUNTS", "IP Stations"),
    ("acd agents", "ACD 에이전트", None, "Logged-In ACD Agents"),
]


@dataclass
class ItemSummary:
    command: str
    item: str
    status: str  # OK | 확인필요 | 판정 안 함
    count: int  # 확인한 레코드 수
    issues: int  # 주의 이상 건수 (알람은 미해결 MAJOR 수)
    detail: str
    solution: str = ""  # CM | AES | G450 … (정기점검 표의 솔루션 칸)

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
        groups = (meta or {}).get("groups")
        head = ""
        if groups:
            head = (coverage(groups) or f"그룹 {sum(1 for g in groups if g.checked)}개 모두 확인") + ", "
        if not bad:
            return head + f"멤버 {len(records)}개 모두 in-service"
        counts: dict[str, int] = {}
        for r in bad:
            counts[r["state"]] = counts.get(r["state"], 0) + 1
        return head + f"멤버 {len(records)}개 중 비정상 {len(bad)} (" + ", ".join(f"{k} {v}" for k, v in counts.items()) + ")"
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
    if command == "display time":
        from .rules import seconds_text

        return ", ".join(f"CM {r['time']}" + ("" if r["diff"] is None else f" (수집 PC 와 차이 {seconds_text(r['diff'])})" if r["diff"]
                                              else " (수집 PC 와 일치)") for r in records)
    if command == "save translation":
        return ", ".join(f"{r['status']} (코드 {r['code']})" for r in records)
    if command == "status aes link":
        return f"연결된 링크 {len(records)}개 (" + ", ".join(r["server"] for r in records) + ")"
    if command == "status aes cti":
        bad = [r for r in records if r["state"].lower() != "established"]
        if not bad:
            return f"CTI 링크 {len(records)}개 모두 established"
        return f"CTI 링크 {len(records)}개 중 비정상 {len(bad)} (" + ", ".join(f"{r['link']} {r['state']}" for r in bad) + ")"
    if command == "status aes interface":
        return ", ".join(f"{r['node']} {r['status'] or '-'} (Enabled {r['enabled']}, 연결 {r['connections']})" for r in records)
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
    if command == "display capacity":
        from .parsers.capacity import find
        from .rules import CAPACITY_WARN_RATIO, capacity_ratio

        parts = []
        for _, label, section, name in CAPACITY_KEYS:
            r = find(records, name, section)
            if r and r["used"] is not None:
                parts.append(f"{label} {r['used']}/{r['limit']}")
        high = sum(1 for r in records if (capacity_ratio(r) or 0) >= CAPACITY_WARN_RATIO)
        if high:
            parts.append(f"한도 {CAPACITY_WARN_RATIO:.0%} 이상 {high}개")
        if (meta or {}).get("software_load"):
            parts.append(f"소프트웨어 {meta['software_load']}")
        return ", ".join(parts) or f"{len(records)}줄"
    if command == "status health":
        r = records[0]
        text = f"점유율 {r['occ']}%" if r.get("occ") is not None else "점유율 -"
        if r.get("major"):
            text += f", MAJOR 알람 {r['major']}건 (현장 조치)"
        busy = [f"{label} {r[k]}" for k, label in (("busy_trk", "트렁크"), ("busy_stn", "내선"), ("busy_oth", "기타")) if r.get(k)]
        text += (", busy-out " + "·".join(busy) + " (참고)") if busy else ", busy-out 없음"
        cabs = (meta or {}).get("cabinets", [])
        if cabs:
            mj = sum(c["major"] for c in cabs)
            text += f", 캐비닛 {len(cabs)}개" + (f" (MAJOR {mj}, 현장 조치)" if mj else "")
        if r.get("overload_entry"):
            text += f", 최근 과부하 {r['overload_entry']} (참고)"
        return text
    if command == "list configuration software":
        r = records[0]
        text = r["version_memory"] or "-"
        if r["version_disk"] and r["version_disk"] != r["version_memory"]:
            text += f" (디스크 {r['version_disk']})"
        if r["trans_disk"]:
            text += f", 번역 저장 {r['trans_disk']}"
            if r["trans_memory"] and r["trans_memory"] != r["trans_disk"]:
                text += f" (메모리 {r['trans_memory']}, 저장 필요)"
        if r["second_copy"]:
            text += f", 두 번째 사본 {r['second_copy']}"
        return text
    if command == "list measurements occupancy summary":
        from .parsers.occupancy import hour_label, peak

        p = peak(records, meta or {})
        low = min(r["occupancy"] for r in records)
        return f"피크 {hour_label(p['hour'])} {p['occupancy']:g}% (최저 {low:g}%, {len(records)}개 시간대)"
    if command == "test results":
        return ", ".join(f"{r['mtce']} {r['test_no']} {r['result']}" + (f" ({r['error_code']})" if r["error_code"] else "")
                         for r in records)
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
            if command in ("status aes link", "status aes cti") and not parsed.unparsed:
                out.append(ItemSummary(command, ITEM_NAMES[command], CHECK, 0, 1, "연결된 링크가 하나도 없음"))
                continue
            text = f"해석한 항목 없음 (해석 못 한 줄 {len(parsed.unparsed)}개, 출력 형식 확인)"
            m = parsed.meta
            if command == "status media-gateways" and {"links_up", "links_down", "major"} <= m.keys():
                text += f". 화면 합계: 링크 up {m['links_up']}, down {m['links_down']}, MAJOR {m['major']}"
            out.append(ItemSummary(command, ITEM_NAMES.get(command, command), CHECK, 0, 0, text))
            continue
        text = detail(command, recs, parsed.meta)
        status = CHECK if issues else OK
        if command == "status trunk" and coverage(parsed.meta.get("groups", [])):
            status = CHECK  # 확인하지 않은 그룹이 있음 (문구는 detail 에)
        missing = sum(1 for f in result.findings if f.command == "교차 점검" and f.value == "미등록")
        if command == "list station" and missing:
            text += f" — 미등록 IP 단말 {missing}개"
        if command == "list station" and any(f.value == "확인 안 됨" for f in result.findings):
            text += " — IP 단말 등록 여부 확인 안 됨 (list registered-ip-stations 없음)"
        if parsed.unparsed:
            status, issues = CHECK, issues + len(parsed.unparsed)
            text += f" — 해석 못 한 줄 {len(parsed.unparsed)}개, 원문 확인"
        elif command in NO_CRITERIA and not issues:
            status = UNJUDGED
            text += " — 정상 기준이 없는 명령, 직접 확인"
        out.append(ItemSummary(command, ITEM_NAMES.get(command, command), status, len(recs), issues, text))
    return out + list(extra)
