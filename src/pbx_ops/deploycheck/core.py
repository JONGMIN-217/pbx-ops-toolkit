"""VM 배포 전 입력값 사전 검사 (install_vm.py 에 넣을 값 + KVM 호스트 상태).

현장에서 실제로 배포가 실패했던 경우를 규칙으로 만든 것 (사용자 제공 사례, 2026-12-09):
- 디스크 여유 부족: 64GB 중 56GB 사용 상태에서 배포 실패
- SMGR DNS 0.0.0.0: SMGR 설치 검증 단계에서 실패
- CM 이중화 상대(peer) IP 칸에 호스트 IP 를 넣는 실수
- 관리용 VM 을 다른 브리지(다른 대역)에 붙여 통신 불가

호스트 정보는 점검 PC 에서 붙여 넣은 명령 출력으로 받는다 (장비에 접속하지 않음):
- `df -h /var/lib/libvirt` (또는 `df -h`) → 여유 공간
- `ip -br addr` (또는 `ip addr`) → 브리지·인터페이스 IP 대역
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field

ERROR, CHECK, OK = "오류", "확인필요", "OK"
PRODUCTS = ("cm", "smgr", "aes", "sm", "기타")
IMAGE_DIR = "/var/lib/libvirt"


@dataclass
class Plan:
    product: str = "cm"
    vm_name: str = ""
    ip: str = ""
    prefix: str = "24"  # 넷마스크 또는 접두사 길이 (255.255.255.0 / 24)
    gateway: str = ""
    dns: list[str] = field(default_factory=list)
    host_ip: str = ""  # KVM 호스트 관리 IP
    peer_ip: str = ""  # CM 이중화 상대 서버 IP (단독이면 비움)
    bridge: str = ""  # VM 을 붙일 브리지 (예: br0)
    disk_gb: str = ""  # VM 디스크 크기 합계 (GB)


@dataclass
class Check:
    level: str
    item: str
    message: str


@dataclass
class HostInfo:
    free_gb: float | None = None
    free_mount: str = ""
    interfaces: dict[str, list[ipaddress.IPv4Interface]] = field(default_factory=dict)


_SIZE = re.compile(r"^([\d.]+)([KMGTP]?)i?B?$", re.I)
_UNIT = {"": 1 / 1024 ** 3, "K": 1 / 1024 ** 2, "M": 1 / 1024, "G": 1, "T": 1024, "P": 1024 ** 2}


def _gb(size: str) -> float | None:
    m = _SIZE.match(size.strip())
    if not m:
        return None
    return float(m.group(1)) * _UNIT[m.group(2).upper()]


def parse_df(text: str, target: str = IMAGE_DIR) -> tuple[float | None, str]:
    """`df -h` 출력 → (target 이 속한 마운트의 여유 GB, 마운트 위치). 가장 긴 접두사 일치."""
    best: tuple[int, float | None, str] = (-1, None, "")
    for line in text.splitlines():
        toks = line.split()
        if len(toks) < 6 or not toks[-1].startswith("/"):
            continue
        mount, avail = toks[-1], _gb(toks[-3])
        if avail is None:
            continue
        if (target == mount or target.startswith(mount.rstrip("/") + "/") or mount == "/") and len(mount) > best[0]:
            best = (len(mount), avail, mount)
    return best[1], best[2]


_IP_BR = re.compile(r"^(\S+?)(?:@\S+)?\s+(UP|DOWN|UNKNOWN|LOWERLAYERDOWN)\s*(.*)$")
_IP_ADDR_HDR = re.compile(r"^\d+:\s+(\S+?)(?:@\S+)?:\s")
_INET = re.compile(r"\binet (\d+\.\d+\.\d+\.\d+/\d+)")


def parse_ip(text: str) -> dict[str, list[ipaddress.IPv4Interface]]:
    """`ip -br addr` 또는 `ip addr` 출력 → {인터페이스: [IPv4 대역]}."""
    out: dict[str, list[ipaddress.IPv4Interface]] = {}
    current = None
    for line in text.splitlines():
        m = _IP_ADDR_HDR.match(line)
        if m:
            current = m.group(1)
            out.setdefault(current, [])
            continue
        m = _INET.search(line)
        if m and current and line.startswith((" ", "\t")):
            out[current].append(ipaddress.IPv4Interface(m.group(1)))
            continue
        m = _IP_BR.match(line.strip())
        if m:
            name = m.group(1)
            out.setdefault(name, [])
            for tok in m.group(3).split():
                if re.fullmatch(r"\d+\.\d+\.\d+\.\d+/\d+", tok):
                    out[name].append(ipaddress.IPv4Interface(tok))
    return out


def host_info(df_text: str = "", ip_text: str = "") -> HostInfo:
    free, mount = parse_df(df_text) if df_text.strip() else (None, "")
    return HostInfo(free, mount, parse_ip(ip_text) if ip_text.strip() else {})


def _addr(value: str):
    try:
        return ipaddress.IPv4Address(value.strip())
    except ValueError:
        return None


def _network(ip: str, prefix: str):
    p = prefix.strip() or "24"
    try:
        return ipaddress.IPv4Interface(f"{ip.strip()}/{p}").network
    except ValueError:
        return None


def check(plan: Plan, host: HostInfo | None = None) -> list[Check]:
    host = host or HostInfo()
    out: list[Check] = []
    add = lambda lv, item, msg: out.append(Check(lv, item, msg))  # noqa: E731

    ip = _addr(plan.ip)
    if not ip:
        add(ERROR, "VM IP", f"IP 형식 오류: {plan.ip or '(비어 있음)'}")
    net = _network(plan.ip, plan.prefix) if ip else None
    if ip and not net:
        add(ERROR, "넷마스크", f"넷마스크/접두사 형식 오류: {plan.prefix}")

    gw = _addr(plan.gateway)
    if not gw:
        add(ERROR, "게이트웨이", f"게이트웨이 형식 오류: {plan.gateway or '(비어 있음)'}")
    elif ip and gw == ip:
        add(ERROR, "게이트웨이", "게이트웨이가 VM IP 와 같습니다")
    elif net and gw not in net:
        add(ERROR, "게이트웨이", f"게이트웨이 {gw} 가 VM 대역 {net} 밖입니다")
    elif net:
        add(OK, "게이트웨이", f"{gw} (대역 {net})")

    # DNS: SMGR 은 0.0.0.0 이면 설치 검증 실패 (사례)
    dns = [d.strip() for d in plan.dns if d.strip()]
    bad_dns = [d for d in dns if not _addr(d) or d == "0.0.0.0"]
    if plan.product == "smgr" and (not dns or bad_dns):
        add(ERROR, "DNS", "SMGR 은 DNS 를 실제 주소로 넣어야 합니다 (0.0.0.0/빈 값이면 설치 검증 실패 사례)")
    elif bad_dns:
        add(CHECK, "DNS", f"DNS 값 확인: {', '.join(bad_dns)}")
    elif dns:
        add(OK, "DNS", ", ".join(dns))

    # 이중화 상대 IP
    host_ip, peer = _addr(plan.host_ip), _addr(plan.peer_ip)
    if plan.peer_ip.strip():
        if not peer:
            add(ERROR, "이중화 상대 IP", f"형식 오류: {plan.peer_ip}")
        elif host_ip and peer == host_ip:
            add(ERROR, "이중화 상대 IP", "상대 서버 IP 칸에 KVM 호스트 IP 가 들어 있습니다 (자주 나는 실수)")
        elif ip and peer == ip:
            add(ERROR, "이중화 상대 IP", "상대 서버 IP 가 이 VM 의 IP 와 같습니다")
        else:
            add(OK, "이중화 상대 IP", str(peer))
    elif plan.product == "cm":
        add(CHECK, "이중화 상대 IP", "비어 있음: 단독(Simplex) 구성이면 정상")

    if ip and host_ip and ip == host_ip:
        add(ERROR, "VM IP", "VM IP 가 KVM 호스트 IP 와 같습니다")
    for name, addrs in host.interfaces.items():
        if ip and any(a.ip == ip for a in addrs):
            add(ERROR, "VM IP", f"VM IP 가 호스트 인터페이스 {name} 에서 이미 쓰는 주소입니다")

    # 디스크 여유
    need = None
    if plan.disk_gb.strip():
        try:
            need = float(plan.disk_gb)
        except ValueError:
            add(ERROR, "디스크", f"디스크 크기는 숫자(GB)로: {plan.disk_gb}")
    if need is not None and host.free_gb is not None:
        margin = need * 1.1
        lv = OK if host.free_gb >= margin else ERROR
        msg = f"필요 {need:g}GB (+10% 여유 포함 {margin:.0f}GB), 남은 공간 {host.free_gb:.1f}GB ({host.free_mount})"
        add(lv, "디스크", msg + ("" if lv == OK else " → 부족 (64GB 중 56GB 사용 상태에서 배포 실패 사례)"))
    elif need is not None:
        add(CHECK, "디스크", f"필요 {need:g}GB. 호스트 `df -h {IMAGE_DIR}` 결과를 넣으면 여유 공간과 비교합니다")

    # 브리지와 대역
    if plan.bridge.strip():
        br = plan.bridge.strip()
        if host.interfaces:
            if br not in host.interfaces:
                add(ERROR, "브리지", f"호스트에 {br} 가 없습니다 (있는 것: {', '.join(sorted(host.interfaces))})")
            else:
                nets = [a.network for a in host.interfaces[br]]
                if ip and nets and not any(ip in n for n in nets):
                    others = [n for n, addrs in host.interfaces.items() if ip and any(ip in a.network for a in addrs)]
                    hint = f" VM 대역은 {', '.join(others)} 쪽입니다." if others else ""
                    add(ERROR, "브리지", f"{br} 대역({', '.join(map(str, nets))})과 VM IP 대역이 다릅니다.{hint}"
                                         " 다른 브리지에 붙여 통신 안 된 사례 있음")
                elif nets:
                    add(OK, "브리지", f"{br} ({', '.join(map(str, nets))})")
                else:
                    add(CHECK, "브리지", f"{br} 에 IP 가 없어 대역을 비교하지 못했습니다")
        else:
            add(CHECK, "브리지", f"{br}: 호스트 `ip -br addr` 결과를 넣으면 대역을 비교합니다")
    return out


def summary_line(checks: list[Check]) -> str:
    err = sum(1 for c in checks if c.level == ERROR)
    chk = sum(1 for c in checks if c.level == CHECK)
    return f"오류 {err}건, 확인필요 {chk}건" if err or chk else "모든 항목 OK"
