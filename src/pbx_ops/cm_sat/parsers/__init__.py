"""명령별 파서. 각 모듈은 parse(lines) -> ParseResult 를 제공한다."""

from . import alarms, regip, station, trunk

PARSERS = {
    "list station": station.parse,
    "status trunk": trunk.parse,
    "display alarms": alarms.parse,
    "list registered-ip-stations": regip.parse,
}

__all__ = ["PARSERS"]
