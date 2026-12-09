"""list registered-ip-stations 파서.

레코드는 2줄 1세트다.
  1줄: Ext  SetType  ProdID  TCP-Skt  StationIP  NetRgn
  2줄:      NetRgn   Release          GatekeeperIP
"""

from __future__ import annotations

import re

from ..models import ParseResult

EXT_RE = re.compile(r"^\d{3,13}$")


def parse(lines: list[str]) -> ParseResult:
    res = ParseResult(command="list registered-ip-stations")
    current: dict | None = None
    for line in lines:
        s = line.strip()
        if not s or s.startswith(("Station Ext", "or Orig Port")):
            continue
        toks = line.split()
        if not line[0].isspace() and EXT_RE.match(toks[0]) and len(toks) >= 5:
            current = {
                "ext": toks[0],
                "set_type": toks[1],
                "prod_id": toks[2],
                "tcp_skt": toks[3],
                "station_ip": toks[4],
                "station_net_rgn": toks[5] if len(toks) > 5 else "",
                "set_net_rgn": "",
                "release": "",
                "gatekeeper_ip": "",
            }
            res.records.append(current)
        elif line[0].isspace() and current is not None and not current["release"]:
            current["set_net_rgn"] = toks[0] if len(toks) >= 1 else ""
            current["release"] = toks[1] if len(toks) >= 2 else ""
            current["gatekeeper_ip"] = toks[2] if len(toks) >= 3 else ""
        else:
            res.unparsed.append(line)
    return res
