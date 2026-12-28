"""status aes link / cti / interface 파서 (전체 이름 status aesvcs …, 사내 CM 실출력 2026-12-28).

  Srvr/  AE Services     Remote IP        Remote  Local Node      Msgs    Msgs
  Link   Server                           Port                    Sent    Rcvd
  01/02  aes-01                           56706   procr           626     612
                         192.0.2.15

  CTI   Version  Mnt   AE Services      Service       Msgs     Msgs
  Link           Busy  Server           State         Sent     Rcvd
  1     13       no    aes-01           established   15       15

  Local Node        Enabled?  Number of     Status
                              Connections
  procr             yes       2             listening

ASA 저장 파일에는 명령 줄·제목이 없어 열 머리글로 찾는다. link 의 Remote IP 는 다음 줄에 나온다.
"""

from __future__ import annotations

import re

from ..models import ParseResult

LINK, CTI, INTERFACE = "status aes link", "status aes cti", "status aes interface"
COMMANDS = (LINK, CTI, INTERFACE)

_TITLE = re.compile(r"^\s*AE SERVICES\b.*\bSTATUS\s*$")  # 화면 제목 (여러 쪽이면 쪽마다)
_HEADERS = {
    LINK: re.compile(r"^\s*(Srvr/\s+AE Services|Link\s+Server\s+Port)\b"),
    CTI: re.compile(r"^\s*(CTI\s+Version|Link\s+Busy\s+Server)\b"),
    INTERFACE: re.compile(r"^\s*(Local Node\s+Enabled|Connections\s*$)"),
}
_IP = r"(?:\d+\.\d+\.\d+\.\d+|[0-9A-Fa-f]*:[0-9A-Fa-f:.]+)"
_LINK_ROW = re.compile(rf"^\s*(?P<link>\d+/\d+)\s+(?P<server>\S+)\s+(?:(?P<ip>{_IP})\s+)?(?P<port>\d+)\s+"
                       r"(?P<node>\S+)\s+(?P<sent>\d+)\s+(?P<rcvd>\d+)\s*$")
_IP_LINE = re.compile(rf"^\s+(?P<ip>{_IP})\s*$")
# 끊긴 링크는 Version·Server 칸이 빌 수 있다
_CTI_ROW = re.compile(r"^\s*(?P<link>\d+)\s+(?:(?P<version>\d+)\s+)?(?P<busy>yes|no)\s+(?:(?P<server>\S+)\s+)?"
                      r"(?P<state>[A-Za-z][A-Za-z/ -]*?)\s+(?P<sent>\d+)\s+(?P<rcvd>\d+)\s*$")
_IF_ROW = re.compile(r"^\s*(?P<node>\S+)\s+(?P<enabled>yes|no)\s+(?P<connections>\d+)(?:\s+(?P<status>\S.*?))?\s*$")


def command_key(args: str) -> str | None:
    """'status aes' 뒤 글자('link', 'cti-link', 'inter' …) → 명령 키. SAT 는 약어를 받는다."""
    word = (args.split() or [""])[0].lower()
    if word.startswith("cti"):
        return CTI
    for key in (LINK, INTERFACE):
        if word and key.rsplit(" ", 1)[1].startswith(word):
            return key
    return None


def _rows(command: str, lines: list[str]):
    """제목·머리글을 뺀 줄."""
    for line in lines:
        if line.strip() and not _TITLE.match(line) and not _HEADERS[command].match(line):
            yield line


def parse_link(lines: list[str]) -> ParseResult:
    res = ParseResult(command=LINK)
    for line in _rows(LINK, lines):
        if m := _LINK_ROW.match(line):
            res.records.append({**m.groupdict(), "ip": m["ip"] or ""})
        elif (m := _IP_LINE.match(line)) and res.records and not res.records[-1]["ip"]:
            res.records[-1]["ip"] = m["ip"]
        else:
            res.unparsed.append(line)
    return res


def _simple(command: str, row: re.Pattern):
    def parse(lines: list[str]) -> ParseResult:
        res = ParseResult(command=command)
        for line in _rows(command, lines):
            if m := row.match(line):
                res.records.append({k: v or "" for k, v in m.groupdict().items()})
            else:
                res.unparsed.append(line)
        return res
    return parse


parse_cti = _simple(CTI, _CTI_ROW)
parse_interface = _simple(INTERFACE, _IF_ROW)
