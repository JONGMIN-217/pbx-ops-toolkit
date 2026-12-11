"""list registered-ip-stations 파서.

레코드는 2줄 1세트. CM 버전마다 열 배치가 다르다.
- 가상 샘플(구버전 형식): 1줄 Ext SetType ProdID TCP-Skt(y/n) StationIP NetRgn / 2줄 NetRgn Release GatekeeperIP
- 사내 CM 실출력(2026-12-11): 1줄 Ext SetType ProdID StationIP / 2줄 Socket(tcp) NetRgn Release GatekeeperIP
  (머리글 3줄째에 'Socket' 이 있고 TCP Skt 열은 없음)
→ 열 위치 대신 값 모양(IP 주소, y/n, tcp/udp/tls)으로 구분한다.
"""

from __future__ import annotations

import re

from ..models import ParseResult

EXT_RE = re.compile(r"^\d{3,13}$")
IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$|^[0-9a-fA-F:]+:[0-9a-fA-F:]*$")
SOCKETS = {"tcp", "udp", "tls"}
HEADERS = ("Station Ext", "or Orig Port", "Socket", "REGISTERED IP STATIONS")


def _first_line(toks: list[str]) -> dict:
    rec = {"ext": toks[0], "set_type": toks[1] if len(toks) > 1 else "", "prod_id": toks[2] if len(toks) > 2 else "",
           "tcp_skt": "", "station_ip": "", "station_net_rgn": "", "set_net_rgn": "", "release": "",
           "gatekeeper_ip": "", "socket": ""}
    for t in toks[3:]:
        if IP_RE.match(t) and not rec["station_ip"]:
            rec["station_ip"] = t
        elif t.lower() in ("y", "n") and not rec["station_ip"]:
            rec["tcp_skt"] = t
        elif t.isdigit() and rec["station_ip"]:
            rec["station_net_rgn"] = t
    return rec


def _second_line(rec: dict, toks: list[str]) -> None:
    if toks and toks[0].lower() in SOCKETS:
        rec["socket"] = toks.pop(0).lower()
    rest = []
    for t in toks:
        if IP_RE.match(t):
            rec["gatekeeper_ip"] = t
        else:
            rest.append(t)
    if rest:
        rec["set_net_rgn"] = rest[0]
    if len(rest) > 1:
        rec["release"] = rest[1]


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="list registered-ip-stations")
    current: dict | None = None
    for line in lines:
        s = line.strip()
        if not s or s.startswith(HEADERS):
            continue
        toks = line.split()
        if not line[0].isspace() and EXT_RE.match(toks[0]) and len(toks) >= 4:
            current = _first_line(toks)
            res.records.append(current)
        elif line[0].isspace() and current is not None and not current["release"] and not current["gatekeeper_ip"]:
            _second_line(current, toks)
        else:
            res.unparsed.append(line)
    return res
