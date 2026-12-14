from pbx_ops.cm_sat.parsers import alarms, regip, station, trunk
from pbx_ops.cm_sat.preprocess import split_sections


def _lines(text):
    return split_sections(text)[0].lines


def test_station_parse(sample):
    res = station.parse(_lines(sample("list_station.txt")))
    assert not res.unparsed
    assert len(res.records) == 7
    first = res.records[0]
    assert first == {"ext": "21001", "port": "S00001", "name": "Lobby Phone", "type": "9611", "hunt_to": ""}
    by_ext = {r["ext"]: r for r in res.records}
    assert by_ext["21004"]["name"] == "Meeting Room 1"  # 공백 포함 이름
    assert by_ext["21005"]["type"] == "J179SIP"
    assert by_ext["21006"]["port"] == "X"
    assert by_ext["21007"]["port"] == "01A0101"


def test_station_hunt_to_on_second_line_is_not_new_record():
    lines = [
        "Ext/          Port/   Name/                      Room/      Cv1/ COR/  Cable/",
        "21001         S00001  Lobby Phone                           1    1",
        "21009         9611                               no              1",
    ]
    res = station.parse(lines)
    assert len(res.records) == 1
    assert res.records[0]["type"] == "9611"
    assert res.records[0]["hunt_to"] == "21009"


def test_trunk_parse(sample):
    res = trunk.parse(_lines(sample("status_trunk.txt")))
    assert not res.unparsed
    assert len(res.records) == 6
    r = res.records[1]
    assert r["member"] == "0001/002" and r["group"] == "1"
    assert r["state"] == "in-service/active" and r["connected"] == "S00002"
    assert res.records[2]["mtce_busy"] == "yes"


def test_alarm_parse(sample):
    res = alarms.parse(_lines(sample("display_alarms.txt")))
    assert not res.unparsed
    assert len(res.records) == 4
    major, minor_noport, warn, resolved = res.records
    assert major["port"] == "001V1" and major["type"] == "MAJOR" and major["ack"] == "y" and major["active"]
    assert minor_noport["port"] == "" and minor_noport["svc_state"] == "RDY" and minor_noport["ack"] == ""
    assert warn["type"] == "WARNING" and warn["svc_state"] == "OUT"
    assert not resolved["active"] and resolved["resolved"] == "12/06/11:40"


def test_alarm_with_alt_name():
    line = "01B0201   DIG-LINE    n   AltBoard     MINOR   IN          12/08/01:00 00/00/00:00"
    res = alarms.parse([line])
    assert res.records[0]["alt"] == "AltBoard"
    assert res.records[0]["svc_state"] == "IN"


def test_alarm_garbage_goes_to_unparsed():
    res = alarms.parse(["this is not an alarm row"])
    assert res.records == [] and res.unparsed == ["this is not an alarm row"]


def test_regip_parse(sample):
    res = regip.parse(_lines(sample("list_registered_ip_stations.txt")))
    assert not res.unparsed
    assert len(res.records) == 4
    r = res.records[0]
    assert r["ext"] == "21001" and r["set_type"] == "9611" and r["tcp_skt"] == "y"
    assert r["station_ip"] == "192.0.2.11" and r["release"] == "6.8502"
    assert r["gatekeeper_ip"] == "198.51.100.10" and r["set_net_rgn"] == "1"


# 사내 CM 실출력과 같은 배치 (값은 가상). TCP Skt 열 없이 2줄째 앞에 Socket(tcp)
REGIP_REAL_LAYOUT = [
    "Station Ext      Set Type/ Prod ID/    Station IP Address/",
    "or Orig Port     Net Rgn   Release     Gatekeeper IP Address",
    "  Socket",
    "5005             9611      IP_Phone    192.0.2.52",
    "  tcp            1         6.8541      192.0.2.201",
    "5006             9641      IP_Phone    192.0.2.65",
    "  tcp            2         6.8551      192.0.2.201",
]


def test_regip_real_layout():
    res = regip.parse(REGIP_REAL_LAYOUT)
    assert not res.unparsed and len(res.records) == 2
    r = res.records[1]
    assert (r["ext"], r["set_type"], r["station_ip"]) == ("5006", "9641", "192.0.2.65")
    assert (r["socket"], r["set_net_rgn"], r["release"], r["gatekeeper_ip"]) == ("tcp", "2", "6.8551", "192.0.2.201")
    assert r["tcp_skt"] == ""  # 이 형식엔 TCP Skt 열이 없음 → 소켓 판정 안 함


TRUNK_REAL_LAYOUT = [
    "Member    Port    Service State      Mtce Connected Ports",
    "                                     Busy",
    "0080/0001 T000366 in-service/idle    no",
    "0080/0014 T000399 in-service/idle    no",
    "                             TRUNK GROUP STATUS",
    "Member    Port    Service State      Mtce Connected Ports",
    "                                     Busy",
    "0080/0015 T000400 out-of-service-NE  no",
]


def test_trunk_real_layout_four_digit_member_and_page_title():
    res = trunk.parse(TRUNK_REAL_LAYOUT)
    assert not res.unparsed
    assert [r["member"] for r in res.records] == ["0080/0001", "0080/0014", "0080/0015"]
    assert res.records[0]["group"] == "80" and res.records[2]["state"] == "out-of-service-NE"


def test_media_gateways_link_down_and_major():
    from pbx_ops.cm_sat import analyze_text
    from pbx_ops.cm_sat.summary import item_summaries

    text = """status media-gateways
                   BUSY-OUT SUMMARY     H.248 LINK SUMMARY
    Major:    1       Trunks:    0       Links Down:    1     # Logins: 01
    Minor:    0     Stations:    0         Links Up:    1
  Warning:    0
                                GATEWAY STATUS
     Alarms          Alarms          Alarms          Alarms          Alarms
 MG Mj Mn Wn Lk  MG Mj Mn Wn Lk  MG Mj Mn Wn Lk  MG Mj Mn Wn Lk  MG Mj Mn Wn Lk
  1  1| 0| 0|up    2  0| 0| 0|dn
"""
    r = analyze_text(text)
    recs = r.parsed["status media-gateways"].records
    assert [x["mg"] for x in recs] == ["1", "2"]
    items = {(f.target, f.item) for f in r.findings}
    assert ("게이트웨이 2", "H.248 링크") in items and ("게이트웨이 1", "MAJOR 알람") in items
    it = item_summaries(r)[0]
    assert it.status == "확인필요" and it.issues == 2
    assert "down 1" in it.detail and "MAJOR 알람 1건" in it.detail


def test_trunk_group_with_command_echo():
    from pbx_ops.cm_sat.preprocess import split_sections

    text = "list trunk-group\nGrp      No.    Out Que\nNo.  TAC  Group Type   Group Name   Mem  TN  COR CDR Meas Dsp Len\n" \
           "1    #01  isdn         to CO        30   1   1   y   none n   0\n"
    secs = split_sections(text)
    assert [s.command for s in secs] == ["list trunk-group"]
