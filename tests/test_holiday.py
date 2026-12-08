from datetime import date
from pathlib import Path

import pytest

from pbx_ops.holiday.cli import main
from pbx_ops.holiday.core import (
    Holiday,
    InputError,
    build_ranges,
    describe,
    parse_holidays,
    to_ascii_name,
)

SAMPLE = Path(__file__).resolve().parent.parent / "samples" / "holiday" / "kr_2027.txt"


def _h(*days):
    return [Holiday(date.fromisoformat(d), "x") for d in days]


def test_parse_formats_and_range():
    hs = parse_holidays("# c\n2027-02-06 ~ 2027-02-08 설날\n2027.03.01 삼일절\n20270505,어린이날\n")
    assert [h.day.isoformat() for h in hs] == ["2027-02-06", "2027-02-07", "2027-02-08", "2027-03-01", "2027-05-05"]
    assert hs[0].name == "설날" and hs[-1].name == "어린이날"


@pytest.mark.parametrize("bad", ["2027-13-01 x", "hello", "2027-02-08 ~ 2027-02-06 x"])
def test_parse_errors(bad):
    with pytest.raises(InputError):
        parse_holidays(bad)


def test_consecutive_days_merge():
    r = build_ranges(_h("2027-09-14", "2027-09-15", "2027-09-16"))
    assert len(r) == 1 and r[0].days == 3


def test_weekend_bridge():
    # 토 노동절 + 월 대체공휴일 → 토~월 1줄
    r = build_ranges(_h("2027-05-01", "2027-05-03"))
    assert [(x.start, x.end) for x in r] == [(date(2027, 5, 1), date(2027, 5, 3))]
    # 금 + 월 (사이 토·일)도 묶임
    assert len(build_ranges(_h("2027-01-01", "2027-01-04"))) == 1


def test_no_bridge_over_weekday():
    # 월 개천절 대체 ~ 토 한글날 사이 평일 → 따로
    assert len(build_ranges(_h("2027-10-04", "2027-10-09"))) == 2


def test_no_bridge_option():
    assert len(build_ranges(_h("2027-05-01", "2027-05-03"), bridge_weekends=False)) == 2


def test_year_end_split():
    r = build_ranges(_h("2027-12-31", "2028-01-01"))
    assert len(r) == 2


def test_drop_weekend_only():
    hs = _h("2027-06-06", "2027-06-07")  # 일+월 → 묶이면 평일 포함이라 유지
    assert len(build_ranges(hs, drop_weekend_only=True)) == 1
    assert build_ranges(_h("2027-06-06"), drop_weekend_only=True) == []


def test_ascii_names():
    assert to_ascii_name("설날") == "Seollal"
    assert to_ascii_name("대체공휴일(광복절)") == "Liberation Sub"
    assert to_ascii_name("창립기념일") == "Holiday"
    assert to_ascii_name("Company Day") == "Company Day"


def test_describe_hides_sub_when_merged_and_truncates():
    r = build_ranges(parse_holidays("2027-08-15 광복절\n2027-08-16 대체공휴일(광복절)\n"))[0]
    assert describe(r, 15) == "Liberation"
    r2 = build_ranges(parse_holidays("2027-05-01 노동절\n2027-05-02 Company Founding Day\n"))[0]
    assert len(describe(r2, 15)) <= 15


def test_kr_2027_sample_fits_15(capsys):
    assert main([str(SAMPLE)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("holiday-table 입력값: 13줄 / 한도 15줄")
    assert main([str(SAMPLE), "--drop-weekend-only", "--format", "csv"]) == 0
    rows = capsys.readouterr().out.strip().splitlines()
    assert len(rows) == 1 + 12  # 일요일 현충일 제외


def test_over_limit_exit_2(capsys):
    assert main([str(SAMPLE), "--max-entries", "10"]) == 2
    assert "한도 초과" in capsys.readouterr().err


def test_csv_output_file_bom(tmp_path):
    out = tmp_path / "t.csv"
    assert main([str(SAMPLE), "--format", "csv", "-o", str(out)]) == 0
    assert out.read_bytes().startswith(b"\xef\xbb\xbf")


def test_input_error_exit_1(tmp_path, capsys):
    f = tmp_path / "bad.txt"
    f.write_text("2027-02-30 x\n", encoding="utf-8")
    assert main([str(f)]) == 1
