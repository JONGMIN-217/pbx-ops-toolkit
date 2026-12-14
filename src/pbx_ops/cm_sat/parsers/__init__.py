"""명령별 파서. 각 모듈은 parse(lines) -> ParseResult 를 제공한다."""

from . import alarms, media_gw, regip, station, trunk, trunkgroup

PARSERS = {
    "list station": station.parse,
    "status trunk": trunk.parse,
    "display alarms": alarms.parse,
    "list registered-ip-stations": regip.parse,
    "list trunk-group": trunkgroup.parse,
    "status media-gateways": media_gw.parse,
}

__all__ = ["PARSERS"]
