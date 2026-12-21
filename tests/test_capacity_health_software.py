"""display capacity · status health · list configuration software (사내 CM 실출력 2026-12-17)."""

from pathlib import Path

from pbx_ops.cm_sat.analyzer import analyze_text, analyze_texts
from pbx_ops.cm_sat.models import Severity
from pbx_ops.cm_sat.parsers.capacity import find
from pbx_ops.cm_sat.summary import item_summaries

REAL = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "real"


def _read(name):
    return (REAL / name).read_text(encoding="utf-8")


def test_capacity_parse_real():
    r = analyze_text(_read("display_capacity.txt"))
    p = r.parsed["display capacity"]
    assert find(p.records, "Station Capacity", "TOTAL LICENSED CAPACITY") == {
        "section": "TOTAL LICENSED CAPACITY", "name": "Station Capacity", "used": 22, "available": 236, "limit": 258}
    ip = find(p.records, "IP Stations", "CONCURRENT USAGE COUNTS")
    assert (ip["used"], ip["available"], ip["limit"]) == (5, 17995, 18000)
    acd = find(p.records, "Logged-In ACD Agents")
    assert (acd["used"], acd["limit"]) == (0, 3)
    assert find(p.records, "Queue/Call Status Buttons")["limit"] == 47764  # '+' 표시 뗌
    assert find(p.records, "Call Records")["used"] is None  # '-'
    assert find(p.records, "Station Records")["section"] == "VOICE TERMINALS"  # 제목 뒤에 열 머리글이 붙은 줄
    assert p.meta["software_load"] == "R020x.02.0.229.0"
    assert not p.unparsed and not r.findings


def test_capacity_high_usage_is_check():
    text = _read("display_capacity.txt").replace(
        "Station Capacity:      22     236      258", "Station Capacity:     250       8      258")
    r = analyze_text(text)
    f = [x for x in r.findings if x.item == "Station Capacity"]
    assert f and f[0].severity == Severity.NOTICE and f[0].value == "250/258"
    s = item_summaries(r)[0]
    assert s.status == "확인필요" and "한도 90% 이상 1개" in s.detail


def test_health_parse_real():
    r = analyze_text(_read("status_health.txt"))
    p = r.parsed["status health"]
    assert p.records == [{"occ": 0, "logins": 1, "busy_trk": 0, "busy_stn": 0, "busy_oth": 0,
                          "overload_entry": "", "overload_exit": ""}]
    assert not p.unparsed and not r.findings


def test_health_busyout_and_occ():
    text = _read("status_health.txt").replace("OCC:   0%", "OCC:  85%").replace("Trk:   0", "Trk:   2")
    r = analyze_text(text)
    sev = {f.item: f.severity for f in r.findings}
    assert sev["점유율(OCC)"] == Severity.NOTICE and sev["트렁크"] == Severity.INFO
    s = item_summaries(r)[0]
    assert s.status == "확인필요" and "busy-out 트렁크 2 (참고)" in s.detail


def test_software_parse_real():
    r = analyze_text(_read("list_configuration_software.txt"))
    rec = r.parsed["list configuration software"].records[0]
    assert rec["version_memory"] == rec["version_disk"] == "R020x.02.0.229.0"
    assert rec["trans_disk"] == "10:00 pm WED DEC 16, 2026" and rec["second_copy"] == "good"
    assert not r.findings


def test_software_translation_not_saved():
    text = _read("list_configuration_software.txt").replace(
        "Memory Resident: 10:00 pm  WED DEC 16, 2026", "Memory Resident: 11:30 am  THU DEC 17, 2026")
    r = analyze_text(text)
    assert any("save translation" in f.reason for f in r.findings)
    assert "저장 필요" in item_summaries(r)[0].detail


def test_summaries_ok_lines():
    r = analyze_texts([(n, _read(n)) for n in
                       ("display_capacity.txt", "status_health.txt", "list_configuration_software.txt")])
    rows = {s.item: s for s in item_summaries(r)}
    assert rows["용량·라이선스"].detail.startswith("라이선스 스테이션 22/258, IP Stations 5/18000, ACD 에이전트 0/3")
    assert rows["시스템 상태"].detail == "점유율 0%, busy-out 없음"
    assert rows["소프트웨어 버전"].status == "OK"


def test_occupancy_real():
    r = analyze_text(_read("list_measurements_occupancy_summary.txt"))
    p = r.parsed["list measurements occupancy summary"]
    assert len(p.records) == 24 and p.meta["peak_hour"] == "600" and not p.unparsed
    assert p.records[0] == {"hour": "1700", "occupancy": 0.4, "total_calls": 0, "tandem_calls": 0, "total_conn": 1,
                            "intcom_atmpts": 1, "inc_atmpts": 0, "out_atmpts": 0, "pnet_atmpts": 0}
    s = item_summaries(r)[0]
    assert s.status == "OK" and s.detail == "피크 06:00 0.43% (최저 0.39%, 24개 시간대)"


def test_occupancy_high_is_check():
    text = _read("list_measurements_occupancy_summary.txt").replace("600                  0.43", "600                 85.10")
    r = analyze_text(text)
    assert [f.target for f in r.findings] == ["06:00 시간대"]
    assert item_summaries(r)[0].status == "확인필요"


def test_occupancy_report_row():
    from pbx_ops.report_fill.fill import Layout, plan_updates

    r = analyze_text(_read("list_measurements_occupancy_summary.txt"))
    cells = {"F23": "#list measurements occupancy summary",
             "G23": " CP (                  % )           SM (                    % )      "}
    updates, warns = plan_updates(cells, r, Layout())
    assert updates["G23"].startswith(" CP (  0.43  % )") and "SM (                    % )" in updates["G23"]
    assert any("SM 칸은 비워 둠" in w for w in warns)
    # 이미 적은 칸은 그대로
    assert "G23" not in plan_updates({"F23": cells["F23"], "G23": "CP ( 1 % ) SM ( 2 % )"}, r, Layout())[0]
