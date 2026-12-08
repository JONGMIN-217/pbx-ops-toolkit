"""이상 판정 규칙.

판정 기준을 한 곳에 모아, 실샘플이 들어왔을 때 여기만 고치면 되게 한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .models import Finding, Severity


@dataclass
class RuleOptions:
    # 이 버전보다 낮은 IP 단말 펌웨어를 '주의'로 표시 (예: "6.8"). None 이면 검사 안 함.
    min_release: str | None = None


# ---------------------------------------------------------------- list station
def check_stations(records: list[dict]) -> list[Finding]:
    out = []
    for r in records:
        if r["port"] == "X":
            out.append(
                Finding(
                    "list station", f"내선 {r['ext']}", "포트", "X", Severity.NOTICE,
                    "포트 미할당(하드웨어 없이 등록된 내선). 미사용이면 정리 대상, 사용 예정이면 포트 할당 필요",
                )
            )
    return out


# ---------------------------------------------------------------- status trunk
def check_trunks(records: list[dict]) -> list[Finding]:
    out = []
    groups: dict[str, list[dict]] = {}
    for r in records:
        groups.setdefault(r["group"], []).append(r)
        state = r["state"].lower()
        target = f"트렁크 {r['member']} ({r['port']})"
        if not state.startswith("in-service"):
            sev = Severity.CRITICAL if "out-of-service" in state or state.startswith("oos") else Severity.WARNING
            where = ""
            if "-ne" in state:
                where = " (NE: 우리 쪽 장비 측 원인)"
            elif "fe" in state:
                where = " (FE: 상대국/통신사 측 원인)"
            out.append(Finding("status trunk", target, "서비스 상태", r["state"], sev,
                               f"정상(in-service) 아님{where}. 회선·보드 상태와 알람 확인"))
        if r["mtce_busy"].lower() in ("yes", "y"):
            out.append(Finding("status trunk", target, "Mtce Busy", r["mtce_busy"], Severity.NOTICE,
                               "유지보수 busy 상태. 작업 중이 아니면 release 필요 여부 확인"))
    for g, members in groups.items():
        bad = [m for m in members if not m["state"].lower().startswith("in-service")]
        if members and len(bad) == len(members):
            out.append(Finding("status trunk", f"트렁크 그룹 {g}", "그룹 전체", f"{len(bad)}/{len(members)} 비정상",
                               Severity.CRITICAL, "그룹 전 회선 비정상: 해당 루트 발착신 불가 가능성"))
    return out


# ---------------------------------------------------------------- display alarms
_ALARM_SEV = {"MAJOR": Severity.CRITICAL, "MINOR": Severity.WARNING, "WARNING": Severity.NOTICE}


def check_alarms(records: list[dict]) -> list[Finding]:
    out = []
    for r in records:
        if not r["active"]:
            continue
        port = r["port"] or "-"
        target = f"{r['maint']} @ {port}"
        ack = "확인(ack)됨" if r["ack"] else "미확인"
        svc = f", 서비스 {r['svc_state']}" if r["svc_state"] else ""
        out.append(Finding("display alarms", target, "미해결 알람", r["type"], _ALARM_SEV[r["type"]],
                           f"발생 {r['alarmed']}, {ack}{svc}. 해당 MO 의 error log·test 결과 확인"))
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
