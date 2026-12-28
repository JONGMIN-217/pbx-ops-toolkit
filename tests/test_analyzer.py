from pbx_ops.cm_sat import Severity, analyze_text
from pbx_ops.cm_sat.rules import RuleOptions, _older_than


def _keys(result):
    return {(f.command, f.target, f.item) for f in result.findings}


def test_station_only(sample):
    r = analyze_text(sample("list_station.txt"))
    assert ("list station", "내선 21006", "포트") in _keys(r)
    assert {f.item: f.severity for f in r.findings} == {"포트": Severity.INFO, "IP 등록": Severity.NOTICE}
    assert any("교차 점검" in n for n in r.notes)


def test_trunk_findings(sample):
    r = analyze_text(sample("status_trunk.txt"))
    sev = {(f.target, f.item): f.severity for f in r.findings}
    assert sev[("트렁크 0001/004 (001V104)", "서비스 상태")] == Severity.CRITICAL
    assert sev[("트렁크 0001/005 (001V105)", "서비스 상태")] == Severity.CRITICAL
    assert sev[("트렁크 0001/003 (001V103)", "Mtce Busy")] == Severity.NOTICE
    assert len(r.findings) == 3  # 그룹 전체 장애는 아님


def test_whole_trunk_group_down():
    text = (
        "status trunk 2\n   TRUNK GROUP STATUS\n"
        "0002/001 T00001 out-of-service-FE no\n"
        "0002/002 T00002 OOS/FE-idle no\n"
    )
    r = analyze_text(text)
    assert ("status trunk", "트렁크 그룹 2", "그룹 전체") in _keys(r)


def test_alarms_major_only_by_default(sample):
    r = analyze_text(sample("display_alarms.txt"))
    assert [f.value for f in r.findings] == ["MAJOR"]
    assert any("--all-alarms" in n for n in r.notes)


def test_alarms_only_active(sample):
    r = analyze_text(sample("display_alarms.txt"), opts=RuleOptions(all_alarms=True))
    assert [f.value for f in r.findings] == ["MAJOR", "MINOR", "WARNING"]
    assert [f.severity for f in r.findings] == [Severity.CRITICAL, Severity.WARNING, Severity.NOTICE]


def test_regip_firmware_option(sample):
    text = sample("list_registered_ip_stations.txt")
    assert {f.item for f in analyze_text(text).findings} == {"TCP 소켓"}
    r = analyze_text(text, opts=RuleOptions(min_release="6.8"))
    fw = [f for f in r.findings if f.item == "펌웨어"]
    assert [f.target for f in fw] == ["내선 21004"]


def test_combined_cross_check(sample):
    r = analyze_text(sample("combined_daily_check.txt"), opts=RuleOptions(min_release="6.8"))
    cross = [f for f in r.findings if f.command == "교차 점검"]
    # 21002 만 미등록. 21005(SIP), 21006(X), 21007(아날로그)은 대상 아님
    assert [f.target for f in cross] == ["내선 21002 (Sales Team A)"]
    assert r.summary() == {
        "list station": 7,
        "list registered-ip-stations": 3,
        "status trunk": 6,
        "display alarms": 4,
    }
    # 심각도 내림차순 정렬
    sevs = [int(f.severity) for f in r.findings]
    assert sevs == sorted(sevs, reverse=True)
    assert not any("해석하지 못한" in n for n in r.notes)


def test_nothing_recognized():
    r = analyze_text("hello\nworld\n")
    assert r.findings == [] and r.parsed == {}
    assert r.notes


def test_forced_type():
    r = analyze_text("0001/001 T00001 out-of-service-NE no\n", forced_command="status trunk")
    assert len(r.findings) == 1  # 그룹 전체가 비정상이면 그룹 1건으로 묶음
    assert "out-of-service-NE 1" in r.findings[0].reason and "NE:" in r.findings[0].reason


def test_version_compare():
    assert _older_than("6.6302", "6.8")
    assert not _older_than("6.8502", "6.8")
    assert not _older_than("6.8", "6.8")
    assert _older_than("4.0.9.0", "4.0.12.0")
    assert not _older_than("7.1", "6.8")
