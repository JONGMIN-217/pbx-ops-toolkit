import csv
import io

from pbx_ops.cm_sat.cli import main
from conftest import SAMPLES


def test_markdown_stdout(capsys):
    assert main([str(SAMPLES / "combined_daily_check.txt")]) == 0
    out = capsys.readouterr().out
    assert out.startswith("## CM SAT 점검 결과")
    assert "| 심각 | status trunk |" in out


def test_csv_file_has_bom(tmp_path):
    out = tmp_path / "r.csv"
    assert main([str(SAMPLES / "status_trunk.txt"), "--format", "csv", "-o", str(out)]) == 0
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # 엑셀에서 한글 깨짐 방지
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    assert rows[0][0] == "심각도" and len(rows) == 4


def test_multiple_files_cross_check(capsys):
    main([str(SAMPLES / "list_station.txt"), str(SAMPLES / "list_registered_ip_stations.txt"), "--format", "text"])
    out = capsys.readouterr().out
    # 단독 샘플끼리는 21001~21004 모두 등록되어 있으므로 미등록 없음
    assert "미등록" not in out


def test_fail_on(capsys):
    assert main([str(SAMPLES / "status_trunk.txt"), "--fail-on", "심각"]) == 2
    assert main([str(SAMPLES / "list_station.txt"), "--fail-on", "경고"]) == 0


def test_stdin_with_type(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("0001/001 T00001 in-service/idle no\n"))
    assert main(["--type", "trunk"]) == 0
    assert "이상 항목이 없습니다" in capsys.readouterr().out


def test_unrecognized_input_exit_1(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("nothing here\n"))
    assert main([]) == 1


def test_missing_file(capsys):
    assert main(["/nonexistent/file.txt"]) == 1
