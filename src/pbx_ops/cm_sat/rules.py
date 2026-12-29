"""이상 판정 규칙.

판정 기준을 한 곳에 모아, 실샘플이 들어왔을 때 여기만 고치면 되게 한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .models import Finding, Severity
from .trunk_groups import GroupState, is_in_service


@dataclass
class RuleOptions:
    # 이 버전보다 낮은 IP 단말 펌웨어를 '주의'로 표시 (예: "6.8"). None 이면 검사 안 함.
    min_release: str | None = None
    # 알람: 기본은 MAJOR 만 표에 올림 (현장 기준: MINOR/WARNING 은 보고 안 함). True 면 전체
    all_alarms: bool = False


# ---------------------------------------------------------------- list station
def check_stations(records: list[dict]) -> list[Finding]:
    out = []
    for r in records:
        if r["port"] == "X":
            out.append(
                Finding(
                    "list station", f"내선 {r['ext']}", "포트", "X", Severity.INFO,
                    "포트 미할당(하드웨어 없이 등록된 내선). 미사용이면 정리 대상, 사용 예정이면 포트 할당 필요",
                )
            )
    return out


# ---------------------------------------------------------------- status trunk
def _is_bad(r: dict) -> bool:
    return not is_in_service(r)


def check_trunks(records: list[dict], group_states: list[GroupState] | tuple = ()) -> list[Finding]:
    """그룹 전 회선이 비정상이면 멤버별 행 대신 그룹 1행(상태별 개수)으로 묶는다
    (실출력: 그룹 96 멤버 255개 전부 OOS/FE-idle → 255행이면 표를 읽을 수 없음, 2026-12-16).
    group_states: list trunk-group 과 합친 그룹 정보. 있으면 그룹 이름을 붙이고, 멤버가 덜 나온 그룹을 알린다."""
    out = []
    labels = {g.group: g.label for g in group_states}
    groups: dict[str, list[dict]] = {}
    for r in records:
        groups.setdefault(r["group"], []).append(r)
    whole_down = {g for g, ms in groups.items() if ms and all(_is_bad(m) for m in ms)}
    for r in records:
        state = r["state"].lower()
        target = f"트렁크 {r['member']} ({r['port']})"
        if _is_bad(r) and r["group"] not in whole_down:
            sev = Severity.CRITICAL if "out-of-service" in state or state.startswith("oos") else Severity.WARNING
            out.append(Finding("status trunk", target, "서비스 상태", r["state"], sev,
                               f"정상(in-service) 아님{_where(state)}. 회선·보드 상태와 알람 확인"))
        if r["mtce_busy"].lower() in ("yes", "y"):
            out.append(Finding("status trunk", target, "Mtce Busy", r["mtce_busy"], Severity.NOTICE,
                               "유지보수 busy 상태. 작업 중이 아니면 release 필요 여부 확인"))
    for g in sorted(whole_down, key=lambda x: int(x) if x.isdigit() else 0):
        members = groups[g]
        counts: dict[str, int] = {}
        for m in members:
            counts[m["state"]] = counts.get(m["state"], 0) + 1
        states = ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1]))
        where = _where(" ".join(counts).lower())
        out.append(Finding("status trunk", f"트렁크 그룹 {labels.get(g, g)}", "그룹 전체", f"{len(members)}/{len(members)} 비정상",
                           Severity.CRITICAL,
                           f"그룹 전 회선 비정상 ({states}){where}: 해당 루트 발착신 불가 가능성. 회선·보드 상태와 알람 확인"))
    for g in group_states:
        if g.checked and g.seen < g.expected:
            out.append(Finding("status trunk", f"트렁크 그룹 {g.label}", "확인한 멤버", f"{g.seen}/{g.expected}",
                               Severity.NOTICE, "일부 멤버만 출력됨. 다음 페이지까지 저장했는지 확인"))
    return out


def _where(state: str) -> str:
    if "-ne" in state:
        return " (NE: 우리 쪽 장비 측 원인)"
    if "fe" in state:
        return " (FE: 상대국/통신사 측 원인)"
    return ""


# ---------------------------------------------------------------- display alarms
_ALARM_SEV = {"MAJOR": Severity.CRITICAL, "MINOR": Severity.WARNING, "WARNING": Severity.NOTICE}

# MO(Maintenance Name)별 확인 안내. 일반적인 안내이며 현장 기준으로 보정한다.
MO_HINTS = {
    "DIG-IP-S": "IP 단말 미등록/통신 불가. 단말 전원·네트워크·로그인 확인 (status station)",
    "H323-SGR": "H.323 시그널링 그룹 상태 확인 (status signaling-group)",
    "PLAT-ALM": "서버 플랫폼 알람. 서버 로그·SMI 알람 확인",
    "MG-DS1": "게이트웨이 E1/T1 보드. 회선 연결·클럭 확인 (status trunk, show faults)",
    "MG-ANA": "게이트웨이 아날로그 보드. 보드·포트 상태 확인",
    "CO-TRK": "CO 트렁크 멤버 (Alt Name = 그룹/멤버). status trunk 로 상태 확인",
    "SEC-CDR": "CDR 관련 알람. CDR 링크 상태 확인 (status cdr-link)",
}


def check_alarms(records: list[dict], ext_names: dict[str, str] | None = None,
                 all_alarms: bool = False) -> list[Finding]:
    """미해결 알람. 같은 알람이 여러 줄이면 1행으로 합치고 건수를 적는다.

    all_alarms=False 면 MAJOR 만 (MINOR/WARNING 은 MO별 집계 참고에만 나옴).
    """
    ext_names = ext_names or {}
    grouped: dict[tuple, list[dict]] = {}
    for r in records:
        if not r["active"] or (not all_alarms and r["type"] != "MAJOR"):
            continue
        key = (r["port"], r["maint"], r["alt"], r["type"], r["svc_state"], r["alarmed"])
        grouped.setdefault(key, []).append(r)
    out = []
    for (port, maint, alt, typ, svc, alarmed), rows in grouped.items():
        target = f"{maint} @ {port or '-'}"
        if alt:
            who = ext_names.get(alt)
            target += f" (내선 {alt}{' ' + who if who else ''})" if alt.isdigit() else f" ({alt})"
        ack = "확인(ack)됨" if any(r["ack"] for r in rows) else "미확인"
        svc_txt = f", 서비스 {svc}" if svc else ""
        dup = f", 동일 {len(rows)}건" if len(rows) > 1 else ""
        hint = MO_HINTS.get(maint, "해당 MO 의 error log·test 결과 확인")
        out.append(Finding("display alarms", target, "미해결 알람", typ, _ALARM_SEV[typ],
                           f"발생 {alarmed}, {ack}{svc_txt}{dup}. {hint}"))
    return out


def alarm_summary(records: list[dict]) -> str:
    """MO별 미해결 알람 집계 (예: DIG-IP-S WARNING 13건)."""
    counts: dict[tuple[str, str], int] = {}
    for r in records:
        if r["active"]:
            k = (r["maint"], r["type"])
            counts[k] = counts.get(k, 0) + 1
    order = {"MAJOR": 0, "MINOR": 1, "WARNING": 2}
    items = sorted(counts.items(), key=lambda kv: (order[kv[0][1]], -kv[1]))
    return ", ".join(f"{m} {t} {n}건" for (m, t), n in items)


# ---------------------------------------------------------------- list trunk-group
def check_trunk_groups(records: list[dict]) -> list[Finding]:
    """멤버 0개 그룹은 참고(정보)만. 시험·예비 그룹이 흔해서 확인필요로 올리지 않는다
    (사내 CM 의 멤버 0 그룹은 테스트용, 사용자 확인 2026-12-14)."""
    out = []
    for r in records:
        if r["members"] == 0:
            out.append(Finding("list trunk-group", f"트렁크 그룹 {r['group']} ({r['name'] or r['type']})",
                               "멤버 수", "0", Severity.INFO,
                               "멤버가 없는 그룹. 시험·예비 그룹이면 정상, 사용 중이어야 하면 멤버 추가 필요"))
    return out


# ---------------------------------------------------------------- status media-gateways
def check_media_gateways(records: list[dict], meta: dict) -> list[Finding]:
    """게이트웨이 링크 끊김·MAJOR 알람은 확인필요. MINOR/WARNING 은 보고 대상 아님(알람 기준과 같음).
    busy-out 은 관리자가 일부러 건 상태라 참고(정보)로만."""
    out = []
    for r in records:
        target = f"게이트웨이 {r['mg']}"
        if r["link"] != "up":
            out.append(Finding("status media-gateways", target, "H.248 링크", r["link"], Severity.CRITICAL,
                               "CM 과 링크 끊김: 게이트웨이 전원·네트워크·MGC 설정 확인 (G450 show mgc)"))
        if r["major"]:
            out.append(Finding("status media-gateways", target, "MAJOR 알람", str(r["major"]), Severity.CRITICAL,
                               "게이트웨이 MAJOR 알람: 현장 조치 대상 (display alarms, G450 show faults)"))
    for key, label in (("busy_trunks", "트렁크"), ("busy_stations", "내선")):
        if meta.get(key):
            out.append(Finding("status media-gateways", "busy-out", label, str(meta[key]), Severity.INFO,
                               f"busy-out 된 {label} {meta[key]}개. 작업 중이 아니면 release 필요 여부 확인"))
    return out


# ---------------------------------------------------------------- list registered-ip-stations
def _version_key(v: str) -> tuple:
    """펌웨어 버전 비교 키.

    96x1 H.323 단말은 6.8502(=6.8.5.02)처럼 점 1개 + 붙은 숫자로 표시하므로
    점이 1개면 소수로 비교한다 (6.6302 < 6.8 < 6.8502).
    점이 여러 개면 (예: 4.0.12.0) 자리별 정수로 비교한다.
    """
    v = v.strip()
    if v.count(".") == 1:
        try:
            return (0, Decimal(v))
        except InvalidOperation:
            pass
    parts = []
    for p in v.replace("_", ".").split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return (1, tuple(parts))


def _older_than(v: str, base: str) -> bool:
    a, b = _version_key(v), _version_key(base)
    if a[0] != b[0]:  # 표기 방식이 다르면 첫 자리(메이저)만 비교
        return _version_key(v.split(".")[0])[1] < _version_key(base.split(".")[0])[1]
    return a < b


def check_registered(records: list[dict], opts: RuleOptions) -> list[Finding]:
    out = []
    for r in records:
        target = f"내선 {r['ext']}"
        if r["tcp_skt"].lower() == "n":
            out.append(Finding("list registered-ip-stations", target, "TCP 소켓", "n", Severity.NOTICE,
                               "TCP 시그널링 소켓 미수립. 단말 재부팅 후 재확인, 지속되면 네트워크(방화벽/NAT) 점검"))
        if opts.min_release and r["release"] and _older_than(r["release"], opts.min_release):
            out.append(Finding("list registered-ip-stations", target, "펌웨어", r["release"], Severity.NOTICE,
                               f"기준 버전({opts.min_release}) 미만. 펌웨어 업그레이드 검토"))
    return out


# ---------------------------------------------------------------- 교차 점검
def check_unregistered(stations: list[dict], registered: list[dict]) -> list[Finding]:
    """list station 의 H.323 IP 단말 중 list registered-ip-stations 에 없는 내선.

    - 포트가 S##### 인 내선만 대상 (IP 단말)
    - SIP 단말(타입이 SIP 로 끝남)은 Session Manager 에 등록하므로 제외
    """
    reg = {r["ext"] for r in registered}
    out = []
    for s in stations:
        if not s["port"].startswith("S") or s["type"].upper().endswith("SIP"):
            continue
        if s["ext"] not in reg:
            out.append(Finding("교차 점검", f"내선 {s['ext']} ({s['name'] or '이름 없음'})", "IP 등록", "미등록",
                               Severity.WARNING,
                               f"list station 에는 IP 단말({s['type']})로 있으나 등록 목록에 없음. 단말 전원·네트워크·로그인 확인"))
    return out


def check_registration_unknown(stations: list[dict]) -> list[Finding]:
    """등록 목록이 없으면 IP 단말이 등록돼 있는지 알 수 없다 → 정상으로 보지 않는다."""
    ip = [s for s in stations if s["port"].startswith("S") and not s["type"].upper().endswith("SIP")]
    if not ip:
        return []
    return [Finding("교차 점검", f"IP 단말 {len(ip)}개", "IP 등록", "확인 안 됨", Severity.NOTICE,
                    "list registered-ip-stations 결과가 없어 등록 여부를 확인하지 못함")]


# ---------------------------------------------------------------- display capacity
CAPACITY_WARN_RATIO = 0.9  # 한도의 90% 이상 쓰면 확인필요 (증설·라이선스 검토)


def capacity_ratio(r: dict) -> float | None:
    """사용률 (0~1). '(%)' 항목은 Used 칸이 이미 % 값. 한도가 없거나 0 이면 None."""
    if r.get("used") is None:
        return None
    if "(%)" in r["name"]:
        return r["used"] / 100
    if not r.get("limit"):
        return None
    return r["used"] / r["limit"]


def check_capacity(records: list[dict]) -> list[Finding]:
    out = []
    for r in records:
        ratio = capacity_ratio(r)
        if ratio is not None and ratio >= CAPACITY_WARN_RATIO:
            value = f"{r['used']}%" if "(%)" in r["name"] else f"{r['used']}/{r['limit']}"
            out.append(Finding("display capacity", r["section"] or "용량", r["name"], value, Severity.NOTICE,
                               f"한도의 {ratio:.0%} 사용. 라이선스·용량 증설 필요 여부 검토"))
    return out


# ---------------------------------------------------------------- status health
OCC_WARN = 80  # 프로세서 점유율(%) 이 이 값 이상이면 확인필요


def check_health(records: list[dict], meta: dict) -> list[Finding]:
    out = []
    for r in records:
        if r.get("major"):
            out.append(Finding("status health", "시스템", "MAJOR 알람", str(r["major"]), Severity.CRITICAL,
                               "MAJOR 알람: 현장 조치 대상 (display alarms)"))
        if r.get("occ") is not None and r["occ"] >= OCC_WARN:
            out.append(Finding("status health", "시스템", "점유율(OCC)", f"{r['occ']}%", Severity.NOTICE,
                               f"프로세서 점유율 {OCC_WARN}% 이상. 트래픽·list measurements occupancy 확인"))
        if r.get("overload_entry"):
            out.append(Finding("status health", "시스템", "트래픽 과부하", r["overload_entry"], Severity.INFO,
                               "최근 트래픽 과부하 구간 기록 있음 (참고)"))
        for key, label in (("busy_trk", "트렁크"), ("busy_stn", "내선"), ("busy_oth", "기타")):
            if r.get(key):
                out.append(Finding("status health", "busy-out", label, str(r[key]), Severity.INFO,
                                   f"busy-out 된 {label} {r[key]}개. 작업 중이 아니면 release 필요 여부 확인"))
    for c in meta.get("cabinets", []):
        if c["major"]:
            out.append(Finding("status health", f"캐비닛 {c['cab']}", "MAJOR 알람", str(c["major"]), Severity.CRITICAL,
                               "MAJOR 알람: 현장 조치 대상 (display alarms)"))
    return out


# ---------------------------------------------------------------- list configuration software
def check_software(records: list[dict]) -> list[Finding]:
    out = []
    for r in records:
        if r["version_memory"] and r["version_disk"] and r["version_memory"] != r["version_disk"]:
            out.append(Finding("list configuration software", "소프트웨어", "버전", f"{r['version_memory']} / 디스크 {r['version_disk']}",
                               Severity.WARNING, "메모리와 디스크 버전이 다름. 업그레이드 진행 중인지 확인"))
        if r["trans_memory"] and r["trans_disk"] and r["trans_memory"] != r["trans_disk"]:
            out.append(Finding("list configuration software", "번역(translation)", "저장 시각",
                               f"메모리 {r['trans_memory']} / 디스크 {r['trans_disk']}", Severity.NOTICE,
                               "메모리와 디스크 번역이 다름. save translation 필요 여부 확인"))
        if r["second_copy"] and r["second_copy"].lower() != "good":
            out.append(Finding("list configuration software", "번역(translation)", "디스크 두 번째 사본", r["second_copy"],
                               Severity.NOTICE, "두 번째 사본이 good 아님. save translation 후 재확인"))
    return out


# ---------------------------------------------------------------- test results (test license 등)
def check_test_results(records: list[dict]) -> list[Finding]:
    """PASS 가 아닌 시험은 확인필요 (정상 화면: LIC-ERR 1484 PASS, 사용자 12-23)."""
    out = []
    for r in records:
        if r["result"].upper() != "PASS":
            code = f", Error Code {r['error_code']}" if r["error_code"] else ""
            out.append(Finding("test results", r["mtce"], f"Test {r['test_no']}", f"{r['result']}{code}",
                               Severity.WARNING, "시험 결과가 PASS 아님. 현장 확인"))
    return out


# ---------------------------------------------------------------- list measurements occupancy summary
def check_occupancy(records: list[dict]) -> list[Finding]:
    """시간대별 점유율이 OCC_WARN(%) 이상이면 확인필요 (status health 와 같은 기준)."""
    from .parsers.occupancy import hour_label

    return [Finding("list measurements occupancy summary", f"{hour_label(r['hour'])} 시간대", "점유율",
                    f"{r['occupancy']:g}%", Severity.NOTICE,
                    f"점유율 {OCC_WARN}% 이상. 피크 트래픽·장애 여부 확인") for r in records if r["occupancy"] >= OCC_WARN]


# ---------------------------------------------------------------- status aes link / cti / interface
# 정상 화면은 사내 CM 실출력(2026-12-28): link 는 연결된 AES 만 나오고, cti 는 established, interface 는 yes·listening.
# 끊긴 화면은 아직 실출력이 없어, 정상 글자와 다르면 모두 확인 대상으로 올린다.
def check_aes_link(links: list[dict], interfaces: list[dict] | None = None, cti: list[dict] | None = None) -> list[Finding]:
    """끊긴 AES 는 목록에서 빠지므로 interface 의 연결 수, cti 의 AES 이름과 맞춰 본다."""
    out = []
    if interfaces is not None:
        total = sum(int(r["connections"]) for r in interfaces)
        if total != len(links):
            out.append(Finding("status aes link", "AES 연결", "연결 수", f"{len(links)}/{total}", Severity.WARNING,
                               "status aes interface 의 연결 수와 다름. 끊겼다 붙은 AES 가 있는지 확인"))
    names = {r["server"] for r in links}
    for server in sorted({r["server"] for r in cti or [] if r["server"]} - names):
        out.append(Finding("status aes link", f"AES {server}", "연결", "목록에 없음", Severity.CRITICAL,
                           "CTI 링크에는 있는 AES 가 연결 목록에 없음. AES 서비스와 네트워크 확인"))
    return out


def check_aes_cti(records: list[dict]) -> list[Finding]:
    out = []
    for r in records:
        target = f"CTI 링크 {r['link']}" + (f" ({r['server']})" if r["server"] else "")
        if r["state"].lower() != "established":
            out.append(Finding("status aes cti", target, "서비스 상태", r["state"], Severity.CRITICAL,
                               "established 아님. AES 의 TSAPI 링크와 CM 의 CTI 링크 설정 확인"))
        if r["busy"].lower() != "no":
            out.append(Finding("status aes cti", target, "Mnt Busy", r["busy"], Severity.NOTICE,
                               "유지보수 busy 상태. 작업 중이 아니면 release 필요 여부 확인"))
    return out


def check_aes_interface(records: list[dict]) -> list[Finding]:
    """쓰지 않는(Enabled no) 인터페이스는 다른 인터페이스가 listening 이면 참고만."""
    out = []
    alive = any(r["enabled"] == "yes" and r["status"].lower() == "listening" for r in records)
    for r in records:
        if r["enabled"] == "yes" and r["status"].lower() == "listening":
            continue
        off = r["enabled"] != "yes"
        out.append(Finding("status aes interface", f"인터페이스 {r['node']}", "Enabled" if off else "상태",
                           r["enabled"] if off else r["status"] or "-",
                           Severity.INFO if off and alive else Severity.CRITICAL,
                           "사용하지 않게 설정된 인터페이스" if off else "listening 아님. AES 가 CM 에 접속할 수 없음"))
    return out


# ---------------------------------------------------------------- display time / save translation
TIME_LIMIT = 60  # 초. 수집 PC 시각과 이보다 많이 다르면 확인필요 (임시 기준 2026-12-28, 사용자 확인 전)


def seconds_text(sec: int) -> str:
    if sec < 60:
        return f"{sec}초"
    if sec < 3600:
        return f"{sec // 60}분 {sec % 60}초"
    return f"{sec // 86400}일 {sec % 86400 // 3600}시간" if sec >= 86400 else f"{sec // 3600}시간 {sec % 3600 // 60}분"


def check_time(records: list[dict]) -> list[Finding]:
    out = []
    for r in records:
        if r["diff"] is None:
            out.append(Finding("display time", "CM 시각", "비교", r["time"], Severity.NOTICE,
                               "비교할 시각이 파일에 없음 (자동 수집 결과에만 있음). 현재 시각과 직접 비교"))
        elif r["diff"] > TIME_LIMIT:
            out.append(Finding("display time", "CM 시각", "차이", seconds_text(r["diff"]), Severity.WARNING,
                               f"CM {r['time']}, 수집 PC {r['pc_time']}. PC 시각이 맞는지 먼저 보고 NTP 동기화 확인"))
    return out


def check_save(records: list[dict]) -> list[Finding]:
    return [Finding("save translation", "번역 저장", "결과", f"{r['status']} (코드 {r['code']})", Severity.CRITICAL,
                    "저장에 성공하지 않음. 오류 코드를 확인하고 다시 저장")
            for r in records if not (r["status"].lower().startswith("success") and r["code"] == "0")]
