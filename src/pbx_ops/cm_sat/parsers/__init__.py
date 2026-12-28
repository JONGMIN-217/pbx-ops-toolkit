"""명령별 파서. 각 모듈은 parse(lines) -> ParseResult 를 제공한다."""

from . import aesvcs, alarms, capacity, health, media_gw, occupancy, regip, software, station, systime, trunk, trunkgroup, testresults

PARSERS = {
    "list station": station.parse,
    "status trunk": trunk.parse,
    "display alarms": alarms.parse,
    "list registered-ip-stations": regip.parse,
    "list trunk-group": trunkgroup.parse,
    "status media-gateways": media_gw.parse,
    "display capacity": capacity.parse,
    "status health": health.parse,
    "list configuration software": software.parse,
    "list measurements occupancy summary": occupancy.parse,
    "test results": testresults.parse,
    aesvcs.LINK: aesvcs.parse_link,
    aesvcs.CTI: aesvcs.parse_cti,
    aesvcs.INTERFACE: aesvcs.parse_interface,
    systime.TIME: systime.parse_time,
    systime.SAVE: systime.parse_save,
}

__all__ = ["PARSERS"]
