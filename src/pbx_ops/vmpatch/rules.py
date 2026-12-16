"""내장 규칙 + 사용자 규칙 파일(JSON) 읽기.

network-ifaces 교체 코드는 사내 CM deploy 매뉴얼 기준. 실제 install_vm.py(CM OVA)로 적용 확인(2026-12-16).
smgr103-session-timeout 은 사용자 실무 목록 기준(호출 형태 미확인).
"""

from __future__ import annotations

import json
from pathlib import Path

from .engine import Rule

# 사내 CM deploy 매뉴얼(KVM)의 교체 코드 그대로 (2026-12-10 사용자 제공).
# 원래 함수는 KVM 호스트(Rocky 등)에서 인터페이스 목록을 못 가져와 배포가 멈춤 → /sys/class/net 에서 읽도록 교체
NETWORK_IFACES = '''
def get_network_ifaces():
    """
    Get a list of active network interfaces (excluding loopback)
    """
    ifaces = [iface for iface in os.listdir('/sys/class/net') if iface != 'lo']
    return ifaces
'''

BUILTIN_RULES = [
    Rule(
        id="network-ifaces",
        kind="replace_function",
        description="KVM 배포: get_network_ifaces() 를 /sys/class/net 기반으로 교체 (사내 매뉴얼 코드)",
        function="get_network_ifaces",
        replacement=NETWORK_IFACES,
        needs_imports=["os"],
        required=True,
    ),
    Rule(
        id="smgr103-session-timeout",
        kind="comment_call",
        description="SMGR 10.3: setSessionsTimeout 호출 주석 처리",
        pattern=r"\bsetSessionsTimeout\s*\(",
        product=["smgr"],
        version=["10.3"],
        required=True,
    ),
]


def load_rules_file(path: str | Path) -> list[Rule]:
    """JSON: [{"id": ..., "kind": ..., "description": ..., ...}, ...]
    replacement 는 문자열 또는 줄 목록."""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = data.get("rules", [])
    rules = []
    for d in data:
        d = dict(d)
        if isinstance(d.get("replacement"), list):
            d["replacement"] = "\n".join(d["replacement"])
        for key in ("os", "product", "version"):
            if isinstance(d.get(key), str):
                d[key] = [d[key]]
        try:
            rules.append(Rule(**d))
        except TypeError as e:
            raise ValueError(f"규칙 형식 오류 ({d.get('id', '?')}): {e}") from e
        if rules[-1].kind not in ("comment_call", "replace_function"):
            raise ValueError(f"알 수 없는 규칙 종류: {rules[-1].kind}")
    return rules


def select(rules: list[Rule], os_name, product, version, only: list[str] | None = None) -> list[Rule]:
    picked = [r for r in rules if r.applies(os_name, product, version)]
    if only:
        picked = [r for r in picked if r.id in only]
    return picked
