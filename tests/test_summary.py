"""점검 항목별 요약(정상 항목 포함)과 json 출력."""

import json
from pathlib import Path

from pbx_ops.cm_sat.analyzer import analyze_texts
from pbx_ops.cm_sat.cli import main
from pbx_ops.cm_sat.summary import CHECK, OK, item_summaries

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "samples" / "cm_sat" / "real"
VIRTUAL = ROOT / "samples" / "cm_sat" / "virtual"


def _items(*paths):
    texts = [(p.name, p.read_text(encoding="utf-8")) for p in paths]
    return {it.command: it for it in item_summaries(analyze_texts(texts))}


def test_station_ok_even_with_info_finding():
    it = _items(REAL / "list_station.txt")["list station"]
    # 포트 미할당은 '정보' 등급 → 상태는 OK, 수치만 표시
    assert it.status == OK and it.issues == 0 and it.count == 25
    assert it.detail == "내선 25개 (IP 18, 포트 미할당 1)"


def test_alarm_major_only_counts():
    it = _items(REAL / "display_alarms.txt")["display alarms"]
    assert it.status == CHECK and it.issues == 1
    assert it.detail == "MAJOR 1건 (현장 조치: PLAT-ALM), MAJOR 외 22건 (보고 대상 아님)"


def test_trunk_virtual_sample_needs_check():
    it = _items(VIRTUAL / "status_trunk.txt")["status trunk"]
    assert it.status == CHECK and it.detail == "멤버 6개 중 비정상 2 (out-of-service-NE 1, OOS/FE-idle 1)"


def test_holiday_fields_summary():
    it = _items(REAL / "fields" / "display_holiday_table_1.txt")["display holiday-table"]
    assert it.status == OK and it.item == "공휴일 테이블"
    assert it.detail.startswith("테이블 1개, 입력 ")


def test_same_summary_across_formats():
    a = _items(REAL / "list_station.txt")["list station"]
    b = _items(REAL / "fields" / "list_station.txt")["list station"]
    assert (a.status, a.count) == (b.status, b.count)


def test_markdown_has_summary_table(capsys):
    assert main([str(REAL / "list_station.txt")]) == 0
    out = capsys.readouterr().out
    assert "### 항목별 요약" in out and "| 내선 | list station | OK |" in out
    assert "정상" not in out.split("### 이상 항목")[0]  # 보고서 기준: '정상' 대신 OK


def test_json_output(tmp_path):
    out = tmp_path / "r.json"
    assert main([str(REAL / "list_station.txt"), str(REAL / "display_alarms.txt"),
                 "--format", "json", "-o", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["parsed"] == {"list station": 25, "display alarms": 23}
    status = {i["command"]: i["status"] for i in data["items"]}
    assert status == {"list station": "OK", "display alarms": "확인필요"}
    assert any(f["severity"] == "심각" and f["level"] == 3 for f in data["findings"])
    assert {i["format"] for i in data["inputs"]} == {"screen"}


def test_text_output_lists_items(capsys):
    main([str(REAL / "list_station.txt"), "--format", "text"])
    assert capsys.readouterr().out.startswith("[OK] 내선 (list station): 내선 25개")


def test_unparsed_output_is_not_ok():
    from pbx_ops.cm_sat.analyzer import AnalysisResult
    from pbx_ops.cm_sat.models import ParseResult

    r = AnalysisResult(parsed={"status trunk": ParseResult("status trunk", [], ["odd 1", "odd 2"])})
    it = item_summaries(r)[0]
    assert it.status == CHECK and it.detail == "해석한 항목 없음 (해석 못 한 줄 2개, 출력 형식 확인)"
