"""트렁크 그룹 전체 조회: list trunk-group 에서 그룹 번호를 찾아 status trunk <번호> 를 차례로 실행.

설정에 적는 줄 (CM 명령이 아니라 수집기가 풀어서 실행하는 표시)
  status trunk all   모든 그룹
  status trunk sip   SIP 그룹만 (SM 연결 확인)
"""

from __future__ import annotations

from ..cm_sat.analyzer import analyze_texts

LIST_COMMAND = "list trunk-group"
_SWEEPS = {"status trunk all": None, "status trunk sip": "sip"}


def is_sweep(command: str) -> bool:
    return " ".join(command.lower().split()) in _SWEEPS


def describe(command: str) -> str:
    """'실행할 명령만 보기'에 붙이는 설명."""
    if not is_sweep(command):
        return ""
    kind = "SIP 그룹" if _SWEEPS[" ".join(command.lower().split())] else "그룹"
    return f"  → {LIST_COMMAND} 에서 찾은 {kind}마다 status trunk <번호>"


def group_numbers(list_text: str, command: str) -> tuple[list[str], int]:
    """(조회할 그룹 번호, 해석하지 못한 줄 수). 멤버 0개 그룹은 볼 상태가 없어 뺀다."""
    kind = _SWEEPS[" ".join(command.lower().split())]
    parsed = analyze_texts([(LIST_COMMAND, list_text)]).parsed.get(LIST_COMMAND)
    if parsed is None:
        return [], 0
    nums = [r["group"] for r in parsed.records if r["members"] and (kind is None or r["type"].lower() == kind)]
    return list(dict.fromkeys(nums)), len(parsed.unparsed)


def is_group_screen(text: str, group: str) -> bool:
    """받은 화면이 요청한 그룹의 것인지 (앞 명령이 늦게 끝나 화면이 밀린 경우를 거름)."""
    parsed = analyze_texts([("status trunk", text)]).parsed.get("status trunk")
    return parsed is not None and {r["group"] for r in parsed.records} == {group}
