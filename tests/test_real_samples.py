"""실샘플(마스킹본) 회귀 테스트. 실제 출력 형식이 바뀌지 않았는지 지킨다."""

from pathlib import Path

from pbx_ops.cm_sat import Severity, analyze_text
from pbx_ops.cm_sat.parsers import alarms, station
from pbx_ops.cm_sat.preprocess import split_sections
from pbx_ops.cm_sat.rules import RuleOptions

REAL = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "real"


def _read(name):
    return (REAL / name).read_text(encoding="utf-8")


def test_station_detected_without_title():
    secs = split_sections(_read("list_station.txt"))
    assert [s.command for s in secs] == ["list station"]


def test_station_real_parse():
    res = station.parse(split_sections(_read("list_station.txt"))[0].lines)
    assert not res.unparsed
    assert len(res.records) == 25
    by = {r["ext"]: r for r in res.records}
    assert by["5001"] == {"ext": "5001", "port": "001V406", "name": "", "type": "CallrID", "hunt_to": ""}
    assert by["5002"]["port"] == "" and by["5002"]["name"] == "test" and by["5002"]["type"] == "virtual"
    assert by["5004"]["port"] == "" and by["5004"]["name"] == "" and by["5004"]["type"] == "XMOBILE"
    assert by["5005"]["port"] == "S000007" and by["5005"]["name"] == "User 01"
    assert by["5018"]["hunt_to"] == "5009" and by["5018"]["type"] == "9611"
    assert by["5021"]["name"] == "(Fax) 0X-XXXX-XXXX"
    assert by["5024"]["name"] == "" and by["5024"]["type"] == "9608"


def test_alarms_real_parse():
    secs = split_sections(_read("display_alarms.txt"))
    assert [s.command for s in secs] == ["display alarms"]
    res = alarms.parse(secs[0].lines)
    assert not res.unparsed
    assert len(res.records) == 23
    first = res.records[0]
    assert (first["port"], first["maint"], first["type"], first["ack"]) == ("SERVER", "PLAT-ALM", "MAJOR", "y")
    sgr = res.records[1]
    assert sgr["svc_state"] == "FEB" and sgr["ack"] == ""
    no_port = [r for r in res.records if r["maint"] == "SEC-CDR"]
    assert len(no_port) == 2 and no_port[0]["port"] == ""


def test_real_combined_analysis():
    text = _read("list_station.txt") + "\n" + _read("display_alarms.txt")
    major = [f for f in analyze_text(text).findings if f.command == "display alarms"]
    assert [f.target for f in major] == ["PLAT-ALM @ SERVER"]  # 기본은 MAJOR 만
    r = analyze_text(text, opts=RuleOptions(all_alarms=True))
    alarm_rows = [f for f in r.findings if f.command == "display alarms"]
    # 23줄 중 중복 2쌍(SEC-CDR, CO-TRK)은 1행으로 합쳐짐
    assert len(alarm_rows) == 21
    assert alarm_rows[0].severity == Severity.CRITICAL and alarm_rows[0].value == "MAJOR"
    # DIG-IP-S 알람에 station 이름이 붙음
    assert any(f.target == "DIG-IP-S @ S000051 (내선 5016 User 11)" for f in alarm_rows)
    co = [f for f in alarm_rows if f.target.startswith("CO-TRK")]
    assert len(co) == 1 and "동일 2건" in co[0].reason and "(0002/0001)" in co[0].target
    assert any(n.startswith("미해결 알람 MO별: PLAT-ALM MAJOR 1건, DIG-IP-S WARNING 13건") for n in r.notes)
    # 포트 X 내선은 정보 등급
    x = [f for f in r.findings if f.command == "list station"]
    assert [(f.target, f.severity) for f in x] == [("내선 5003", Severity.INFO)]
    assert not any("해석하지 못한" in n for n in r.notes)


def test_real_regip_and_trunk_with_station_cross_check():
    from pbx_ops.cm_sat.analyzer import analyze_texts
    from pbx_ops.cm_sat.summary import item_summaries

    names = ["list_station.txt", "list_registered_ip_stations.txt", "status_trunk_80.txt", "display_alarms.txt"]
    texts = [(n, (REAL / n).read_text(encoding="utf-8")) for n in names]
    r = analyze_texts(texts)
    assert r.summary()["list registered-ip-stations"] == 5 and r.summary()["status trunk"] == 20
    assert not r.parsed["list registered-ip-stations"].unparsed and not r.parsed["status trunk"].unparsed
    unreg = [f for f in r.findings if f.command == "교차 점검"]
    dig_ip = [a for a in r.parsed["display alarms"].records if a["maint"] == "DIG-IP-S" and a["active"]]
    assert len(unreg) == len(dig_ip) == 13  # 미등록 단말 수 = DIG-IP-S 알람 수
    items = {i.command: i.status for i in item_summaries(r)}
    assert items["status trunk"] == "OK" and items["list registered-ip-stations"] == "OK"


def test_trunk_group_real():
    from pbx_ops.cm_sat.summary import item_summaries

    r = analyze_text(_read("list_trunk_group.txt"))
    p = r.parsed["list trunk-group"]
    assert not p.unparsed and len(p.records) == 11
    by = {x["group"]: x for x in p.records}
    assert by["2"]["name"] == "00-0000-0000(Corp.Fax KT)" and by["2"]["type"] == "co"
    assert by["96"]["members"] == 255 and by["99"]["name"] == "H.323 OFFICE6 TO LAB8"
    # 멤버 0 그룹은 참고(정보)만. 설정 목록이라 정상 기준이 없음 → OK 가 아니라 판정 안 함
    assert [f.target for f in r.findings] == ["트렁크 그룹 99 (H.323 OFFICE6 TO LAB8)"]
    assert r.findings[0].severity == Severity.INFO
    it = item_summaries(r)[0]
    assert (it.item, it.status) == ("트렁크 그룹", "판정 안 함")
    assert it.detail == "트렁크 그룹 11개 (sip 1, co 2, isdn 8), 멤버 0개 그룹 1 (참고) — 정상 기준이 없는 명령, 직접 확인"


def test_media_gateways_real():
    from pbx_ops.cm_sat.summary import item_summaries

    r = analyze_text(_read("status_media_gateways.txt"))
    p = r.parsed["status media-gateways"]
    assert not p.unparsed
    assert p.records == [{"mg": "1", "major": 0, "minor": 0, "warning": 4, "link": "up"}]
    assert p.meta["busy_trunks"] == 1 and p.meta["links_down"] == 0 and p.meta["warning"] == 4
    it = item_summaries(r)[0]
    assert (it.item, it.status) == ("게이트웨이", "OK")
    assert it.detail == "게이트웨이 1대 (링크 up 1), MAJOR 외 알람 4건 (보고 대상 아님), busy-out 트렁크 1 (참고)"


def test_status_trunk_96_all_oos_real():
    """그룹 96 멤버 255개 전부 OOS/FE-idle (2026-12-16) → 그룹 1행으로 묶음."""
    from pbx_ops.cm_sat.summary import item_summaries

    r = analyze_text(_read("status_trunk_96.txt"))
    p = r.parsed["status trunk"]
    assert len(p.records) == 255 and not p.unparsed
    assert {x["state"] for x in p.records} == {"OOS/FE-idle"}
    assert len(r.findings) == 1
    f = r.findings[0]
    assert (f.target, f.value, f.severity) == ("트렁크 그룹 96", "255/255 비정상", Severity.CRITICAL)
    assert "OOS/FE-idle 255" in f.reason and "FE: 상대국/통신사" in f.reason
    it = item_summaries(r)[0]
    assert it.status == "확인필요" and it.detail == "멤버 255개 중 비정상 255 (OOS/FE-idle 255)"


def _gateways(text):
    from pbx_ops.cm_sat.analyzer import analyze_texts
    from pbx_ops.cm_sat.summary import item_summaries

    [item] = item_summaries(analyze_texts([("status_media_gateways.txt", text)]))
    return item


def test_media_gateway_broken_row_uses_totals():
    """경고가 100건을 넘어 CM 이 줄을 깨뜨려 보낸 화면: 화면 합계(링크·MAJOR)로 판정한다."""
    text = _read("status_media_gateways_warning100.txt")
    item = _gateways(text)
    assert item.status == "OK" and item.count == 1
    assert "링크 up 1" in item.detail and "MAJOR 외 알람 111건" in item.detail and "화면 합계로 판정" in item.detail
    down = text.replace("Links Down:    0", "Links Down:    1")
    assert _gateways(down).status == "확인필요" and "down 1" in _gateways(down).detail
    assert _gateways(text.replace("Major:    0", "Major:    2")).status == "확인필요"
    assert _gateways(text.replace("Links Down:    0", "")).status == "확인필요"  # 합계가 없으면 판정하지 않음
    assert _gateways(text + "Unknown LINE\n").status == "확인필요"
