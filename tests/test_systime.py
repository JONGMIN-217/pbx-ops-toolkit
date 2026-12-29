"""display time·save translation all 해석과 보고서 Server Time·Save 행. 실샘플은 사내 CM (2026-12-28)."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from pbx_ops.cm_sat.analyzer import analyze_texts
from pbx_ops.cm_sat.parsers import systime
from pbx_ops.cm_sat.summary import item_summaries
from pbx_ops.collect import runner, safety, sites
from pbx_ops.collect.config import parse_config
from pbx_ops.report_fill import fields, planner, review
from sunt_fake import CLEAR_BODY, ESC, PROMPT, FakeSunt, FakeSuntChannel
from test_sunt import FakeTransport

REAL = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "real"
TIME = (REAL / "display_time.txt").read_text(encoding="utf-8")
SAVE = (REAL / "save_translation_all.txt").read_text(encoding="utf-8")
CM_TIME = datetime(2026, 12, 28, 17, 22, 55)


def collected(offset, wait=1):
    """수집 PC 시각이 CM 보다 offset 초 빠른 자동 수집 결과."""
    start = CM_TIME + timedelta(seconds=offset)
    return TIME + systime.pc_line(start, start + timedelta(seconds=wait))


def item(text):
    return item_summaries(analyze_texts([("t", text)]))[0]


def test_real_screens_are_read_completely():
    r = analyze_texts([("a", TIME), ("b", SAVE)])
    assert not any(p.unparsed for p in r.parsed.values())
    assert r.parsed[systime.TIME].records[0]["time"] == "2026-12-28 17:22:55"
    assert r.parsed[systime.SAVE].records == [{"status": "Success, see SMI File Synchronization for LSP/ESS status", "code": "0"}]


def test_title_of_collected_screen_is_not_an_unread_line():
    """자동 수집 화면에는 ASA 파일에 없는 명령 줄과 제목이 있다 (사내 CM 2026-12-29)."""
    text = "display time\n                               DATE AND TIME\n\n" + collected(1, 0)
    assert item(text).status == "OK"


@pytest.mark.parametrize("offset, status", [(0, "OK"), (-1, "OK"), (60, "OK"), (61, "확인필요"), (-70, "확인필요"), (86400, "확인필요")])
def test_time_difference(offset, status):
    assert item(collected(offset)).status == status


def test_time_without_reference_is_not_ok():
    assert item(TIME).status == "확인필요"


@pytest.mark.parametrize("text", [TIME.replace("December", "Dezember"), TIME + "something new\n"])
def test_unreadable_time_is_not_ok(text):
    assert item(text + systime.pc_line(CM_TIME, CM_TIME)).status == "확인필요"


@pytest.mark.parametrize("old, new, status", [("", "", "OK"), ("status  0", "status  1", "확인필요"), ("Success, see", "Failed, see ", "확인필요")])
def test_save_result(old, new, status):
    assert item(SAVE.replace(old, new) if old else SAVE).status == status


def test_save_is_never_collected():
    assert not any(c.startswith("save") for c in sites.DEFAULT_SAT)
    with pytest.raises(safety.NotAllowed):
        safety.check_sat("save translation all")


class TimeSunt(FakeSunt):
    def feed(self, data):
        if data != "display time\r":
            return super().feed(data)
        now = datetime.now()
        lines = ["display time", "                DATE AND TIME", "        DATE", f"   Day of the Week: {now:%A}    Month: {now:%B}",
                 f"   Day of the Month: {now.day}    Year: {now.year}", "        TIME",
                 f"   Hour: {now.hour}  Minute: {now.minute}   Second: {now.second}   Type: Standard"]
        return (CLEAR_BODY + "".join(f"{ESC}[{r};1H{ln}" for r, ln in enumerate(lines, 1))
                + f"{ESC}7{ESC}[23;0HCommand successfully completed{ESC}8{PROMPT}{CLEAR_BODY}")


def test_collector_writes_pc_time(tmp_path):
    cfg = parse_config("[site]\nname = lab\nhost = 192.0.2.10\nusername = u\n[sat]\ncommands =\n    display time\n")
    res = runner.collect(cfg, FakeTransport(FakeSuntChannel(TimeSunt())), tmp_path, log=lambda m: None)
    assert item(res.sat_texts()[0].read_text(encoding="utf-8")).status == "OK"


# ---------- 보고서 행

@pytest.fixture
def tpl(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "점검내역"
    for col, v in zip("CDEFGH", ["*", "Item", "Description", "Commend", "Status", "Remark"]):
        ws[f"{col}13"] = v
    for r, cmd in {24: "#display time", 46: "#save translation all"}.items():
        ws[f"C{r}"], ws[f"D{r}"], ws[f"F{r}"] = "A", f"항목 {r}", cmd
    p = tmp_path / "t.xlsx"
    wb.save(p)
    return str(p)


def props(tpl, *texts):
    return {p.coord: p for p in review.build(planner.plan_report(tpl, list(texts)), fields.scan(tpl))}


def test_report_rows(tpl):
    by = props(tpl, ("display_time.txt", collected(0)), ("save_translation_all.txt", SAVE))
    assert [(by[c].category, by[c].choice) for c in ("G24", "G46")] == [(review.AUTO, "OK")] * 2


def test_report_time_from_asa_file_needs_person(tpl):
    by = props(tpl, ("report_disp_time.txt", TIME))
    assert (by["G24"].category, by["G24"].choice) == (review.CHECK, None)
    assert any("17:22:55" in e for e in by["G24"].evidence)
    assert by["G46"].category == review.MANUAL
