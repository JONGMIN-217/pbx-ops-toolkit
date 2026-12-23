"""test 명령 결과 화면 파서 (test license 등, 사내 CM 실출력 2026-12-23).

                             TEST RESULTS
    Port        Mtce Name   Alt. Name        Test No.  Result           Error Code
                LIC-ERR                      1484      PASS

ASA 저장 파일에는 명령 줄이 없어 'TEST RESULTS' 제목·열 머리글로 찾는다. 어떤 test 명령인지는 Mtce Name 으로 구분
(LIC-ERR = test license). 레코드: port, mtce, alt, test_no, result, error_code.
"""

from __future__ import annotations

import re

from ..models import ParseResult

HEADER = re.compile(r"^\s*Port\s+Mtce Name\s+Alt\. Name\s+Test No\.\s+Result\s+Error Code", re.I)
_ROW = re.compile(r"^(?P<port>\S*)\s+(?P<mtce>[A-Z][A-Z0-9-]+)\s+(?:(?P<alt>\S+)\s+)?(?P<no>\d+)\s+"
                  r"(?P<result>[A-Z][A-Z-]*)(?:\s+(?P<code>\d+))?\s*$")


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="test results")
    cols = None
    for line in lines:
        if not line.strip():
            continue
        if HEADER.match(line):
            cols = line.index("Mtce Name")
            continue
        m = _ROW.match(line)
        if not m:
            res.unparsed.append(line)
            continue
        port = m.group("port") or ""
        if cols is not None and line[:cols].strip() == "":
            port = ""  # Port 칸이 빈 줄 (LIC-ERR 등)
        res.records.append({"port": port, "mtce": m.group("mtce"), "alt": m.group("alt") or "",
                            "test_no": int(m.group("no")), "result": m.group("result"),
                            "error_code": m.group("code") or ""})
    return res


def license_records(records: list[dict]) -> list[dict]:
    return [r for r in records if r["mtce"] == "LIC-ERR"]
