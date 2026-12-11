from datetime import date
from pathlib import Path

import pytest

from pbx_ops.holiday.cli import main
from pbx_ops.holiday.core import (
    compare,
    parse_table,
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
    assert out.startswith("# holiday-table 입력값: 13줄 / 한도 15줄")
    assert "    02    06  00   00      02    09  23   59\n" in out  # 화면 배치, 설명 칸 비움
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


REAL_TABLE = Path(__file__).resolve().parent.parent / "samples" / "holiday" / "real" / "display_holiday_table_1.txt"

# 테스트용 2024 공휴일 (실샘플 테이블 이름이 2024 라서 비교용으로 사용)
KR_2024 = """2024-01-01 신정
2024-02-09 ~ 2024-02-11 설날
2024-02-12 대체공휴일(설날)
2024-03-01 삼일절
2024-04-10 선거일
2024-05-05 어린이날
2024-05-06 대체공휴일(어린이날)
2024-05-15 부처님오신날
2024-06-06 현충일
2024-08-15 광복절
2024-09-16 ~ 2024-09-18 추석
2024-10-01 임시공휴일
2024-10-03 개천절
2024-10-09 한글날
2024-12-25 성탄절
"""


def test_parse_real_table():
    number, name, entries = parse_table(REAL_TABLE.read_text(encoding="utf-8"))
    assert (number, name, len(entries)) == ("1", "2024", 11)
    assert entries[1].start == (4, 10)  # 정렬 안 된 순서 그대로
    chuseok = [e for e in entries if e.start == (9, 16)][0]
    assert chuseok.end == (9, 18) and chuseok.description == ""


def test_compare_real_table_with_2024():
    _, _, entries = parse_table(REAL_TABLE.read_text(encoding="utf-8"))
    missing, extra = compare(entries, parse_holidays(KR_2024))
    assert [h.day.isoformat() for h in missing] == [
        "2024-02-09", "2024-02-10", "2024-02-11", "2024-02-12", "2024-05-06", "2024-05-15", "2024-10-01",
    ]
    assert extra == []  # 06/01 은 토요일이라 평일 초과로 보지 않음


def test_compare_flags_extra_weekday():
    _, _, entries = parse_table("    03    04  00   00      03    04  23   59\n")
    missing, extra = compare(entries, parse_holidays("2024-03-01 삼일절\n"))
    assert [h.day.day for h in missing] == [1]
    assert [d.isoformat() for d in extra] == ["2024-03-04"]


def test_cli_current_option(tmp_path, capsys):
    f = tmp_path / "kr2024.txt"
    f.write_text(KR_2024, encoding="utf-8")
    assert main([str(f), "--current", str(REAL_TABLE)]) == 0
    out = capsys.readouterr().out
    assert "Name: 2024" in out
    assert "빠짐: 05/15(수) 부처님오신날" in out


def test_desc_option(capsys):
    main([str(SAMPLE), "--desc"])
    assert "Seollal" in capsys.readouterr().out


def test_cp949_csv_from_excel(tmp_path, capsys):
    f = tmp_path / "excel.csv"
    f.write_bytes("2027-05-05,어린이날\r\n".encode("cp949"))
    assert main([str(f)]) == 0
    assert "어린이날" in capsys.readouterr().out


def test_cli_current_with_fields_format(tmp_path, capsys):
    f = tmp_path / "kr2024.txt"
    f.write_text(KR_2024, encoding="utf-8")
    fields = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "real" / "fields" / "display_holiday_table_1.txt"
    assert main([str(f), "--current", str(fields)]) == 0
    assert "빠짐: 05/15(수) 부처님오신날" in capsys.readouterr().out


def test_real_table_slots_count_blank_rows():
    _, _, entries = parse_table(REAL_TABLE.read_text(encoding="utf-8"))
    assert [e.slot for e in entries] == [1, 2, 3, 4, 5, 6, 7, 9, 10, 12, 14]
    fields = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "real" / "fields" / "display_holiday_table_1.txt"
    _, _, fentries = parse_table(fields.read_text(encoding="utf-8"))
    assert [e.slot for e in fentries] == [1, 2, 3, 4, 5, 6, 7, 9, 10, 12, 14]


def test_plan_slots_real_table_to_2027():
    from pbx_ops.holiday.core import plan_slots

    _, _, entries = parse_table(REAL_TABLE.read_text(encoding="utf-8"))
    rows = [(r, "") for r in build_ranges(parse_holidays(SAMPLE.read_text(encoding="utf-8")))]
    plan = {p.slot: p for p in plan_slots(entries, rows)}
    assert len(plan) == 15
    assert plan[1].action == "그대로"                      # 01/01 그대로
    assert plan[7].action == "변경" and f"{plan[7].new.end:%m%d}" == "0816"  # 08/15 → 08/15~08/16 같은 줄
    assert plan[9].action == "변경" and f"{plan[9].new.start:%m%d}" == "0914"  # 추석 같은 줄
    assert plan[2].action == "변경"                        # 04/10(공휴일 아님) 줄 재사용
    assert plan[13].action == "" and plan[15].action == ""
    assert sum(p.new is not None for p in plan.values()) == 13


def test_plan_slots_clears_leftover():
    from pbx_ops.holiday.core import plan_slots

    _, _, entries = parse_table(REAL_TABLE.read_text(encoding="utf-8"))
    rows = [(r, "") for r in build_ranges(parse_holidays("2027-01-01 신정\n"))]
    plan = plan_slots(entries, rows)
    assert sum(p.action == "지우기" for p in plan) == 10


def test_cli_current_prints_slot_plan(capsys):
    assert main([str(SAMPLE), "--current", str(REAL_TABLE)]) == 0
    out = capsys.readouterr().out
    assert "# 줄별 작업" in out
    assert "   7  08/15~08/15  변경     08 15 00 00 / 08 16 23 59" in out


def test_builtin_year_matches_sample_and_extra(capsys):
    from pathlib import Path

    from pbx_ops.holiday import builtin
    from pbx_ops.holiday.cli import main

    sample = Path(__file__).resolve().parents[1] / "samples/holiday/kr_2027.txt"
    assert 2027 in builtin.available_years()
    assert main([str(sample)]) == 0
    from_file = capsys.readouterr().out
    assert main(["--year", "2027"]) == 0
    assert capsys.readouterr().out == from_file
    assert main(["--year", "2027", "--extra", "2027-06-03 임시공휴일"]) == 0
    out = capsys.readouterr().out
    assert "06    03  00   00      06    03  23   59" in out and "임시공휴일" in out
    assert main(["--year", "1999"]) == 1
    assert "없습니다" in capsys.readouterr().err
    assert main(["--year", "2027", "--extra", "2027-13-01 잘못"]) == 1
