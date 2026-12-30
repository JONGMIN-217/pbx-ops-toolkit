"""chronyc sources -v (공식 문서 형식, 가상 샘플) → NTP 동기화 판정·보고서 행."""

from pathlib import Path

import pytest

from pbx_ops.collect import pipeline
from pbx_ops.collect.runner import CollectResult, CommandResult
from pbx_ops.gui.model import build_view
from pbx_ops.linux import chrony
from pbx_ops.report_fill import fields, planner, review

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "samples" / "linux" / "virtual" / "chronyc_sources_v.txt"
TEXT = SAMPLE.read_text(encoding="utf-8")
NO_SYNC = TEXT.replace("^*", "^?").replace("^+", "^?")
HEAD = "MS Name/IP address         Stratum Poll Reach LastRx Last sample\n" + "=" * 79 + "\n"


def test_parse_ignores_legend():
    rows = chrony.parse(TEXT)
    assert [(r["state"], r["name"], r["stratum"], r["reach"]) for r in rows] == [
        ("*", "ntp1.example.net", 2, 0o377), ("+", "ntp2.example.net", 2, 0o377), ("?", "192.0.2.53", 0, 0)]


def test_judge():
    ok, detail = chrony.judge(TEXT)
    assert ok and "ntp1.example.net" in detail and "사용 불가 1개" in detail
    assert not chrony.judge(NO_SYNC)[0]
    assert not chrony.judge(HEAD)[0]  # 등록된 서버 없음
    assert not chrony.judge("506 Cannot talk to daemon\n")[0]
    assert not chrony.judge(HEAD + "^* ntp1.example.net  2  6  0  9h  -1us[ -1us] +/- 4ms\n")[0]


def test_local_clock_row():
    ok, detail = chrony.judge(HEAD + "#* GPS0                          0   4   377    11   -479ns[ -621ns] +/-  134ns\n")
    assert ok and "GPS0" in detail


CM = """dadmin@cm-a> chronyc sources -v
210 Number of sources = 1

/ .- Source state '*' = current synced, '+' = combined , '-' = not combined,
""" + HEAD + "^* 192.0.2.53                    3   8   377   144  +2297ns[-7577ns] +/-   15ms\n"


def test_repeated_output_counts_once():
    """-v 다음 -y 를 이어 붙인 화면: 서버 수는 한 번만 세고, 둘 다 동기화여야 OK."""
    again = CM.replace("sources -v", "sources -y") + "dadmin@cm-a>\n"
    ok, detail = chrony.judge(CM + again)
    assert ok and "NTP 서버 1개" in detail
    assert chrony.item_summary(CM + again).count == 1
    assert not chrony.judge(CM + again.replace("^*", "^?"))[0]
    assert not chrony.judge(CM.replace("^*", "^?") + again)[0]


def test_empty_list_and_count_mismatch():
    row = CM.splitlines()[-1] + "\n"
    ok, detail = chrony.judge(CM.replace(row, "").replace("= 1", "= 0"))
    assert not ok and "NTP 서버가 없음" in detail
    ok, detail = chrony.judge(CM.replace("sources = 1", "sources = 2"))
    assert not ok and "2개 중 1개만 읽음" in detail


def test_two_servers_in_one_file_is_not_ok():
    fs = "[root@fs-a ~]# chronyc sources -v\n" + HEAD + "^* ntp-long-name.ap-north>     2  10   377   770  -1131us[-1093us] +/- 5219us\n"
    ok, detail = chrony.judge(fs)
    assert ok and "ntp-long-name.ap-north>" in detail  # 이름이 잘려 '>' 로 끝나는 줄
    ok, detail = chrony.judge(CM + fs)
    assert not ok and "cm-a, fs-a" in detail


def test_unknown_format_is_not_judged():
    assert chrony.looks_like(TEXT) and chrony.looks_like("506 Cannot talk to daemon")
    assert not chrony.looks_like(HEAD + "^* ntp.example  2  6\n")  # 열이 모자람 → 수동
    assert not chrony.looks_like("Filesystem Size Used\n/dev/sda1 64G 3G\n")


def test_gui_row(tmp_path):
    (tmp_path / "chronyc.txt").write_text(NO_SYNC, encoding="utf-8")
    (tmp_path / "file_server.txt").write_text(TEXT, encoding="utf-8")
    view = build_view([str(tmp_path / "chronyc.txt"), str(tmp_path / "file_server.txt")])
    assert [(i.item, i.status) for i in view.items] == [("NTP 동기화", "확인필요"), ("NTP 동기화 (파일 서버)", "OK")]


@pytest.fixture
def tpl(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "점검내역"
    for col, v in zip("CDEFGH", ["*", "Item", "Description", "Commend", "Status", "Remark"]):
        ws[f"{col}13"] = v
    for r, item in {44: "PBX - NTP Sync Status", 85: "File Server NTP Sync Status"}.items():
        ws[f"C{r}"], ws[f"D{r}"], ws[f"F{r}"] = "U", item, "#chronyc sources -v"
    p = tmp_path / "t.xlsx"
    wb.save(p)
    return p


def _review(tpl, texts):
    plan = planner.plan_report(str(tpl), texts)
    return plan.by_sheet.get("점검내역", {}), {p.coord: p for p in review.build(plan, fields.scan(str(tpl)))}


def test_cm_output_fills_only_cm_row(tpl):
    up, props = _review(tpl, [("shell_chronyc_sources_v.txt", TEXT)])
    assert up == {"G44": "OK"}
    assert props["G44"].category == review.AUTO and any("ntp1" in e for e in props["G44"].evidence)
    fs = props["G85"]  # 파일 서버 출력은 없음: CM 출력을 근거로 보여 주지 않음
    assert fs.category == review.MANUAL and not fs.has_output and fs.choice is None


def test_file_server_by_file_name(tpl):
    up, props = _review(tpl, [("cm.txt", NO_SYNC), ("파일서버_chronyc.txt", TEXT)])
    assert up == {"G85": "OK"}
    assert props["G44"].category == review.CHECK and props["G44"].choice is None


def test_all_outputs_must_sync(tpl):
    up, _ = _review(tpl, [("cm1.txt", TEXT), ("cm2.txt", NO_SYNC)])
    assert up == {}


def test_collect_pipeline_includes_ntp(tmp_path, tpl):
    pytest.importorskip("openpyxl")
    from test_real_samples import REAL

    (tmp_path / "list_station.txt").write_text((REAL / "list_station.txt").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "shell_chronyc_sources_v.txt").write_text(TEXT, encoding="utf-8")
    res = CollectResult(tmp_path, [CommandResult("sat", "list station", True, ["list_station.txt"]),
                                   CommandResult("shell", "chronyc sources -v", True, ["shell_chronyc_sources_v.txt"])])
    post = pipeline.run(res, analyze=True, template=str(tpl), report_out=str(tmp_path / "o.xlsx"))
    assert post.ok and "NTP 동기화" in post.analysis.read_text(encoding="utf-8")
    import openpyxl

    ws = openpyxl.load_workbook(post.report)["점검내역"]
    assert ws["G44"].value == "OK" and ws["G85"].value is None
