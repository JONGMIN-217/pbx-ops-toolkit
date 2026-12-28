"""list trunk-group(그룹 종류·이름·멤버 수)과 status trunk(멤버 상태)를 그룹별로 합친다.

SM 연결은 SIP 트렁크가 in-service 인지로 본다 (사용자 12-28).
"""

from __future__ import annotations

from dataclasses import dataclass, field

SIP = "sip"


@dataclass
class GroupState:
    group: str
    type: str
    name: str
    expected: int  # list trunk-group 의 멤버 수
    seen: int = 0  # status trunk 로 확인한 멤버 수
    bad: dict[str, int] = field(default_factory=dict)  # in-service 아닌 상태 → 멤버 수

    @property
    def bad_count(self) -> int:
        return sum(self.bad.values())

    @property
    def checked(self) -> bool:
        return self.seen > 0

    @property
    def label(self) -> str:
        return f"{self.group} ({self.type}, {self.name})" if self.name else f"{self.group} ({self.type})"

    def text(self) -> str:
        if not self.expected and not self.checked:
            return "멤버 없음"
        if not self.checked:
            return "확인 안 함"
        parts = [f"비정상 {self.bad_count}/{self.seen} (" + ", ".join(f"{k} {n}" for k, n in self.bad.items()) + ")"
                 if self.bad else f"{self.seen}개 모두 in-service"]
        if self.seen < self.expected:
            parts.append(f"멤버 {self.expected}개 중 {self.seen}개만 출력")
        return ", ".join(parts)


def is_in_service(record: dict) -> bool:
    return record["state"].lower().startswith("in-service")


def combine(list_records: list[dict], status_records: list[dict]) -> list[GroupState]:
    """list trunk-group 에 있는 그룹 순서대로. 같은 멤버가 두 번 나오면(파일 중복) 한 번만 센다."""
    groups = {r["group"]: GroupState(r["group"], r["type"].lower(), r["name"], r["members"]) for r in list_records}
    for r in {r["member"]: r for r in status_records}.values():
        g = groups.get(r["group"])
        if g is None:
            continue
        g.seen += 1
        if not is_in_service(r):
            g.bad[r["state"]] = g.bad.get(r["state"], 0) + 1
    return list(groups.values())


def unchecked(groups: list[GroupState]) -> list[GroupState]:
    """멤버가 있는데 status trunk 출력이 없는 그룹."""
    return [g for g in groups if g.expected and not g.checked]


def coverage(groups: list[GroupState]) -> str:
    """'그룹 11개 중 3개만 확인 (확인 안 한 그룹: 1, 2, …)'. 모두 확인했으면 빈 글자."""
    left = unchecked(groups)
    if not left:
        return ""
    total = sum(1 for g in groups if g.expected or g.checked)
    names = ", ".join(g.group for g in left[:20]) + (f" 외 {len(left) - 20}개" if len(left) > 20 else "")
    return f"그룹 {total}개 중 {total - len(left)}개만 확인 (확인 안 한 그룹: {names})"


def ordered(groups: list[GroupState]) -> list[GroupState]:
    """비정상 → 확인 안 함·일부만 출력 → 정상 → 멤버 없음."""
    def rank(g: GroupState) -> int:
        if g.bad:
            return 0
        if g.seen < g.expected:
            return 1
        return 2 if g.checked else 3

    return sorted(groups, key=rank)
