"""내장 규칙 + 사용자 규칙 파일(JSON) 읽기.

내장 규칙의 교체 코드는 실제 install_vm.py 를 보기 전의 추정이다.
실파일을 받으면 패턴·교체 코드를 보정하거나, 현장에서 쓰던 교체 코드를 규칙 파일로 넘기면 된다.
"""

from __future__ import annotations

import json
from pathlib import Path

from .engine import Rule

# Rocky Linux 에는 ifconfig(net-tools) 가 기본 설치되지 않아 인터페이스 목록 함수가 실패하는 문제 대응 (추정)
ROCKY_IFACES = '''
def get_network_ifaces():
    """Return network interface names (lo excluded), read from /sys/class/net."""
    import os
    base = "/sys/class/net"
    return sorted(n for n in os.listdir(base) if n != "lo")
'''

BUILTIN_RULES = [
    Rule(
        id="rocky-ifaces",
        kind="replace_function",
        description="Rocky Linux: get_network_ifaces() 를 /sys/class/net 기반으로 교체",
        function="get_network_ifaces",
        replacement=ROCKY_IFACES,
        os=["rocky"],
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
