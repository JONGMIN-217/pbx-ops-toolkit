from pbx_ops.cm_sat.preprocess import clean_lines, split_sections


def test_clean_lines_removes_noise_and_comments():
    text = "# 가상\r\nlist station    Page   1\r\nCommand successfully completed\r\npress CANCEL to quit --  press NEXT PAGE to continue\r\n21001  S00001\r\n"
    assert clean_lines(text) == ["list station    Page   1", "21001  S00001", ""]


def test_split_detects_each_command(sample):
    secs = split_sections(sample("combined_daily_check.txt"))
    assert [s.command for s in secs] == [
        "list station",
        "list registered-ip-stations",
        "status trunk",
        "display alarms",
    ]


def test_pages_of_same_command_are_merged(sample):
    secs = split_sections(sample("combined_daily_check.txt"))
    station = secs[0]
    assert sum(1 for l in station.lines if l.startswith("2100")) == 7


def test_command_args_kept():
    secs = split_sections("status trunk 12      Page   1\n\n   TRUNK GROUP STATUS\n0012/001 T00001 in-service/idle no\n")
    assert len(secs) == 1
    assert secs[0].command == "status trunk"
    assert secs[0].args == "12"


def test_title_only_without_echo():
    secs = split_sections("        ALARM REPORT\n001V1  MG-DS1  y  MAJOR  y  12/08/07:15 00/00/00:00\n")
    assert secs[0].command == "display alarms"


def test_unknown_text_without_forced_type_is_dropped():
    assert split_sections("0001/001 T00001 in-service/idle no\n") == []


def test_forced_type_used_when_no_header():
    secs = split_sections("0001/001 T00001 in-service/idle no\n", forced_command="status trunk")
    assert secs[0].command == "status trunk"
    assert secs[0].lines[0].startswith("0001/001")
