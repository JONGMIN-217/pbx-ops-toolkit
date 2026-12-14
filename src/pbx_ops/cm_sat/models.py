"""공통 데이터 구조."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum


class Severity(IntEnum):
    """심각도. 값이 클수록 심각하다 (정렬용)."""

    INFO = 0
    NOTICE = 1
    WARNING = 2
    CRITICAL = 3

    @property
    def label(self) -> str:
        return {0: "정보", 1: "주의", 2: "경고", 3: "심각"}[int(self)]


@dataclass(frozen=True)
class Finding:
    """이상 항목 1건 = 보고 표의 한 행."""

    command: str  # 예: "status trunk"
    target: str  # 예: 내선 21001, 트렁크 멤버 0001/004
    item: str  # 점검 항목 (예: "서비스 상태")
    value: str  # 실제 출력 값
    severity: Severity
    reason: str  # 왜 이상인지, 무엇을 확인할지

    def as_row(self) -> list[str]:
        return [self.severity.label, self.command, self.target, self.item, self.value, self.reason]


ROW_HEADER = ["심각도", "명령", "대상", "항목", "값", "판정 사유"]


@dataclass
class Section:
    """붙여 넣은 텍스트에서 잘라낸 명령 1개 분량의 출력."""

    command: str  # 정규화된 명령 키 (list station 등)
    args: str = ""  # 명령 인자 (status trunk 1 의 "1")
    lines: list[str] = field(default_factory=list)


@dataclass
class ParseResult:
    """파서 결과: 레코드 목록 + 해석 못 한 줄."""

    command: str
    records: list[dict] = field(default_factory=list)
    unparsed: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)  # 표 밖 합계 값 (status media-gateways 의 알람·busy-out 수 등)
