"""트렁크 그룹 전체 조회(status trunk all|sip)와 그룹별 결과·SM Link 행 판정. 화면 데이터는 가상."""

from datetime import datetime
from functools import partial
from pathlib import Path

import pytest

from pbx_ops.cm_sat.analyzer import analyze_texts
from pbx_ops.cm_sat.report import to_markdown
from pbx_ops.cm_sat.summary import item_summaries
from pbx_ops.collect import runner, trunks
from pbx_ops.collect.cli import main as collect_main
from pbx_ops.collect.config import parse_config
from pbx_ops.collect.runner import collect
from pbx_ops.gui.model import build_view
from pbx_ops.report_fill import fields, planner, review
from sunt_fake import CLEAR_BODY, ESC, PROMPT, FakeSunt, FakeSuntChannel
from test_sunt import FakeTransport

REAL = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "real"
GROUPS = [("1", "sip", "SM-1", 20), ("2", "sip", "SM-2", 3), ("10", "isdn", "PRI", 2), ("99", "sip", "EMPTY", 0)]


@pytest.fixture(autouse=True)
def fast_screen(monkeypatch):
    """가상 화면은 바로 오므로 화면 안정 대기(0.3초)를 줄인다."""
    monkeypatch.setattr(runner, "SuntSession", partial(runner.SuntSession, settle=0.01))


def list_text(groups=GROUPS):
    rows = [f"{g:<4} {'50' + g:<5}{t:<12} {n:<27} {m:<4} 1   1   y   none n   0" for g, t, n, m in groups]
    return "\n".join(["Grp                                                No.                   Out Que",
                      "No.  TAC  Group Type   Group Name                  Mem  TN  COR CDR Meas Dsp Len", "", *rows]) + "\n"


def status_text(group, count, bad=0, state="out-of-service-NE"):
    rows = [f"{int(group):04d}/{i:04d} T{i:05d}  {state if i <= bad else 'in-service/idle':<18} no" for i in range(1, count + 1)]
    return "\n".join(["Member    Port    Service State      Mtce Connected Ports",
                      "                                     Busy", "", *rows]) + "\n"


class TrunkSunt(FakeSunt):
    """status trunk 를 한 쪽에 14줄씩 돌려주는 가상 화면. silent 그룹은 응답 없음."""

    def __init__(self, silent=(), bad=None, listing=None):
        super().__init__()
        self.silent, self.bad, self.listing = silent, bad or {}, listing or list_text()

    def _pages(self, cmd, title, head, rows):
        chunks = [rows[i:i + 14] for i in range(0, len(rows), 14)]
        out = []
        for i, chunk in enumerate(chunks):
            last = i == len(chunks) - 1
            lines = [f"{cmd}      Page   {i + 1}", "", title, "", *head, *chunk]
            body = CLEAR_BODY + "".join(f"{ESC}[{r};1H{ln}" for r, ln in enumerate(lines, 1))
            msg = "Command successfully completed" if last else "press CANCEL to quit --  press NEXT PAGE to continue"
            out.append(body + f"{ESC}7{ESC}[23;0H{msg}{ESC}8" + (PROMPT + CLEAR_BODY if last else ""))
        self.pages = out[1:]
        return out[0]

    def feed(self, data):
        cmd = data.rstrip("\r")
        if cmd == "list trunk-group":
            self.sent.append(data)
            lines = self.listing.splitlines()
            return self._pages(cmd, "TRUNK GROUPS", lines[:2], lines[3:])
        if cmd.startswith("status trunk "):
            self.sent.append(data)
            g = cmd.split()[-1]
            if g in self.silent:
                return ""
            lines = status_text(g, next(m for n, _, _, m in GROUPS if n == g), self.bad.get(g, 0)).splitlines()
            return self._pages(cmd, "TRUNK GROUP STATUS", lines[:2], lines[3:])
        return super().feed(data)

    def commands(self):
        return [s.strip() for s in self.sent if s.startswith(("list", "status"))]


def run(tmp_path, commands, fake=None, timeout=30):
    cfg = parse_config("[site]\nname = lab\nhost = 192.0.2.10\nusername = inspector\ntimeout = "
                       f"{timeout}\n[sat]\ncommands =\n" + "".join(f"    {c}\n" for c in commands))
    fake = fake or TrunkSunt()
    res = collect(cfg, FakeTransport(FakeSuntChannel(fake)), tmp_path, now=datetime(2026, 12, 28, 10, 0), log=lambda m: None)
    return fake, res


def test_all_groups_are_queried_and_empty_group_skipped(tmp_path):
    fake, res = run(tmp_path, ["status trunk all", "list trunk-group"])
    assert fake.commands() == ["list trunk-group", "status trunk 1", "status trunk 2", "status trunk 10"]
    assert not res.failed
    it = {i.command: i for i in build_view([str(p) for p in res.sat_texts()]).items}["status trunk"]
    assert it.status == "OK" and it.detail == "그룹 3개 모두 확인, 멤버 25개 모두 in-service"


def test_sip_only_runs_list_itself_and_skips_done_group(tmp_path):
    fake, _ = run(tmp_path, ["status trunk 2", "status trunk SIP"])
    assert fake.commands() == ["status trunk 2", "list trunk-group", "status trunk 1"]


def test_one_timeout_does_not_hide_group(tmp_path):
    _, res = run(tmp_path, ["status trunk all"], TrunkSunt(silent=("2",)), timeout=0.3)
    assert [r.command for r in res.failed] == ["status trunk 2"]
    r = analyze_texts([(p.name, p.read_text(encoding="utf-8")) for p in res.sat_texts()])
    assert any("그룹 3개 중 2개만 확인 (확인 안 한 그룹: 2)" in n for n in r.notes)


def test_stops_after_two_timeouts_and_reports_the_rest(tmp_path):
    fake, res = run(tmp_path, ["status trunk all"], TrunkSunt(silent=("1", "2")), timeout=0.3)
    assert "status trunk 10" not in fake.commands()
    assert [r.command for r in res.failed] == ["status trunk 1", "status trunk 2", "status trunk 10"]


def test_unreadable_list_line_is_reported(tmp_path):
    _, res = run(tmp_path, ["status trunk all"], TrunkSunt(listing=list_text() + "77 ??? broken\n"))
    assert "빠진 그룹이 있을 수 있음" in res.failed[0].error


def test_screen_of_other_group_is_rejected():
    assert trunks.is_group_screen(status_text("2", 3), "2")
    assert not trunks.is_group_screen(status_text("2", 3), "10")


def test_dry_run_explains_sweep(tmp_path, capsys):
    p = tmp_path / "s.ini"
    p.write_text("[site]\nname = lab\nhost = 192.0.2.10\nusername = u\n[sat]\ncommands =\n    status trunk sip\n", encoding="utf-8")
    assert collect_main(["--config", str(p), "--dry-run"]) == 0
    assert "SIP 그룹마다 status trunk <번호>" in capsys.readouterr().out


# ---------- 분석: 그룹별 결과

def test_bad_group_first_with_name(tmp_path):
    r = analyze_texts([("l", list_text()), ("a", status_text("1", 20)), ("b", status_text("2", 3, bad=3)), ("c", status_text("10", 2))])
    assert any(f.target == "트렁크 그룹 2 (sip, SM-2)" for f in r.findings)
    table = to_markdown(r).split("### 트렁크 그룹별 상태")[1]
    assert table.index("SM-2") < table.index("SM-1") < table.index("EMPTY")
    assert "| 2 (sip, SM-2) | 비정상 3/3 (out-of-service-NE 3) |" in table


def test_partial_output_is_flagged_and_duplicate_file_counted_once():
    r = analyze_texts([("l", list_text()), ("a", status_text("1", 14)), ("a2", status_text("1", 14))])
    f = next(f for f in r.findings if f.item == "확인한 멤버")
    assert f.value == "14/20"


def test_real_list_and_status_samples():
    names = ["list_trunk_group.txt", "status_trunk_80.txt", "status_trunk_96.txt"]
    r = analyze_texts([(n, (REAL / n).read_text(encoding="utf-8")) for n in names])
    groups = {g.group: g for g in r.parsed["status trunk"].meta["groups"]}
    assert (groups["80"].seen, groups["80"].expected, groups["80"].bad) == (20, 20, {})
    assert groups["96"].bad_count == groups["96"].expected == 255
    assert "2개만 확인" in {i.command: i for i in item_summaries(r)}["status trunk"].detail


# ---------- 보고서 SM Link 행 (양식 39행) / Trunk 행

@pytest.fixture
def tpl(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "점검내역"
    for col, v in zip("CDEFGH", ["*", "Item", "Description", "Commend", "Status", "Remark"]):
        ws[f"{col}13"] = v
    for r, cmd in {39: "#test singnaling-group N, #status trunk-group N", 52: "#list trunk-group N, #status trunk-group N"}.items():
        ws[f"C{r}"], ws[f"D{r}"], ws[f"F{r}"] = "A", f"항목 {r}", cmd
    p = tmp_path / "t.xlsx"
    wb.save(p)
    return str(p)


def props(tpl, *texts):
    return {p.coord: p for p in review.build(planner.plan_report(tpl, list(texts)), fields.scan(tpl))}


LIST = ("list_trunk_group.txt", list_text())
SIP1, SIP2, PRI = (("status_trunk_1.txt", status_text("1", 20)), ("status_trunk_2.txt", status_text("2", 3)),
                   ("status_trunk_10.txt", status_text("10", 2)))


def test_sm_row_ok_when_all_sip_in_service(tpl):
    by = props(tpl, LIST, SIP1, SIP2, PRI)
    assert (by["G39"].category, by["G39"].choice) == (review.AUTO, "OK")
    assert (by["G52"].category, by["G52"].choice) == (review.AUTO, "OK")


def test_sm_row_ignores_non_sip_trouble(tpl):
    by = props(tpl, LIST, SIP1, SIP2, ("status_trunk_10.txt", status_text("10", 2, bad=1)))
    assert by["G39"].choice == "OK" and by["G52"].choice is None


def test_sm_row_blank_when_sip_member_down(tpl):
    p = props(tpl, LIST, SIP1, ("status_trunk_2.txt", status_text("2", 3, bad=1)), PRI)["G39"]
    assert (p.category, p.choice) == (review.CHECK, None)
    assert any("SM-2" in e and "비정상 1/3" in e for e in p.evidence)


def test_partly_checked_needs_person(tpl):
    by = props(tpl, LIST, SIP1)
    for c in ("G39", "G52"):
        assert (by[c].category, by[c].choice) == (review.CHECK, None)
        assert any("확인 안 한 그룹: 2" in e for e in by[c].evidence)


def test_sm_row_without_group_list(tpl):
    p = props(tpl, SIP1)["G39"]
    assert p.choice is None and any("list trunk-group" in e for e in p.evidence)
