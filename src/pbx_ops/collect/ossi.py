"""OSSI 응답 파싱 (SAT 를 프로그램용 터미널 타입으로 열었을 때의 응답 형식).

※ 형식은 공개 자료 기반 추정이며 실장비 출력으로 확인 전이다.
요청:  c<명령>  → t
응답 줄 머리글자:
  c  명령 되울림
  f  필드 ID 목록 (탭 구분)
  d  데이터 (탭 구분, f 와 같은 순서)
  n  레코드 구분 (list 명령에서 다음 행)
  e  오류
  t  응답 끝
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field


@dataclass
class OssiResult:
    command: str
    field_ids: list[str] = field(default_factory=list)
    records: list[list[str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def build_request(command: str, field_ids: list[str] | None = None) -> str:
    lines = [f"c{command}"]
    if field_ids:
        lines.append("f" + "\t".join(field_ids))
    lines.append("t")
    return "\n".join(lines) + "\n"


def parse_response(text: str, command: str = "") -> OssiResult:
    res = OssiResult(command=command)
    current: list[str] = []
    for raw in text.replace("\r", "").split("\n"):
        if not raw:
            continue
        tag, body = raw[0], raw[1:]
        if tag == "c" and not res.command:
            res.command = body.strip()
        elif tag == "f":
            res.field_ids.extend(body.split("\t"))
        elif tag == "d":
            current.extend(body.split("\t"))
        elif tag == "n":
            if current:
                res.records.append(current)
            current = []
        elif tag == "e":
            res.errors.append(body.strip())
        elif tag == "t":
            break
    if current:
        res.records.append(current)
    return res


def to_fields_text(res: OssiResult, header: str) -> str:
    """ASA 'export fields to file' 과 같은 모양(머리 1줄 + 따옴표 CSV)으로 변환.

    필드 순서는 OSSI 순서 그대로라 ASA export 와 다를 수 있다 (실샘플로 확인 필요).
    """
    buf = io.StringIO()
    buf.write(header.rstrip("\n") + "\n")
    w = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\n")
    for rec in res.records:
        w.writerow([v.strip() for v in rec])
    return buf.getvalue()
