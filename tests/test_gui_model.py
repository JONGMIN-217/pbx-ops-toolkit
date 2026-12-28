"""정기점검 화면용 결과 모델 (tkinter 없이)."""

from pathlib import Path

from pbx_ops.gui.model import build_view

REAL = Path(__file__).resolve().parents[1] / "samples" / "cm_sat" / "real"


def test_build_view_rows_and_detail():
    v = build_view([str(REAL / "list_station.txt"), str(REAL / "list_registered_ip_stations.txt")])
    assert [r[:3] for r in v.rows()] == [("내선", "list station", "확인필요"),
                                         ("IP 단말 등록", "list registered-ip-stations", "OK")]
    d = v.detail_text(0)
    summary, findings = d.split("미등록 IP 단말 13개", 1)
    assert "미등록" not in summary and findings.count("미등록") == 13 and "내선 5009" in findings
    assert "이상 내역 없음" in v.detail_text(1)
    assert v.detail_text(9) == ""
    assert v.summary_line() == "항목 2개 중 확인필요 1개"


def test_build_view_missing_file(tmp_path):
    v = build_view([str(tmp_path / "없음.txt")])
    assert v.items == [] and v.errors and v.summary_line() == "인식한 출력이 없습니다."
