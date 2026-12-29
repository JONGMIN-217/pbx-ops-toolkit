"""정기점검 화면용 결과 모델 (tkinter 없이)."""

from pathlib import Path

from pbx_ops.gui.model import build_view

REAL = Path(__file__).resolve().parents[1] / "samples" / "cm_sat" / "real"


def test_build_view_rows_and_detail():
    v = build_view([str(REAL / "list_station.txt"), str(REAL / "list_registered_ip_stations.txt")])
    assert [r[:4] for r in v.rows()] == [("CM", "내선", "list station", "확인필요"),
                                         ("CM", "IP 단말 등록", "list registered-ip-stations", "OK")]
    d = v.detail_text(0)
    summary, findings = d.split("미등록 IP 단말 13개", 1)
    assert "미등록" not in summary and findings.count("미등록") == 13 and "내선 5009" in findings
    assert "이상 내역 없음" in v.detail_text(1)
    assert v.detail_text(9) == ""
    assert v.summary_line() == "항목 2개 중 확인필요 1개"


def test_build_view_missing_file(tmp_path):
    v = build_view([str(tmp_path / "없음.txt")])
    assert v.items == [] and v.errors and v.summary_line() == "인식한 출력이 없습니다."


def test_solution_column(tmp_path):
    root = REAL.parents[1]
    copies = {
        "g450_gw1.txt": root / "g450" / "real" / "show_system_mgc_faults.txt",
        "shell_df_h.txt": None, "vtm_rec1.txt": None, "display_holiday_table_1.txt": None, "memo.txt": None,
        "status_trunk_80.txt": REAL / "status_trunk_80.txt",
    }
    for name, src in copies.items():
        (tmp_path / name).write_text(src.read_text(encoding="utf-8") if src else "unknown text\n", encoding="utf-8")
    failures = [("AES aes1", "swversion", "로그인 실패"), ("CM Standby cm2", "server", "x"), ("CM", "display alarms", "y")]
    rows = build_view([str(tmp_path / n) for n in copies], failures=failures).rows()
    got = {r[1]: r[0] for r in rows}
    assert got["트렁크"] == got["shell_df_h.txt"] == got["수집 실패 (CM)"] == "CM"
    assert got["공휴일 테이블 (display_holiday_table_1.txt)"] == "CM"
    assert got["수집 실패 (AES aes1)"] == "AES" and got["수집 실패 (CM Standby cm2)"] == "CM Standby"
    assert got["G450 장비 (G450-002)"] == "G450" and got["vtm_rec1.txt"] == "녹취" and got["memo.txt"] == "-"
    order = [r[0] for r in rows]
    assert [x for i, x in enumerate(order) if i == 0 or order[i - 1] != x] == ["CM", "CM Standby", "G450", "AES", "녹취", "-"]


def test_detail_shows_unread_lines(tmp_path):
    p = tmp_path / "status_trunk_80.txt"
    p.write_text((REAL / "status_trunk_80.txt").read_text(encoding="utf-8") + "something new\n", encoding="utf-8")
    assert "해석 못 한 줄\n  something new" in build_view([str(p)]).detail_text(0)
