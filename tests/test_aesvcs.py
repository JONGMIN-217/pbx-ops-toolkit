"""status aes link/cti/interface 해석·판정과 보고서 AES·CTI Link 행. 값은 가상, 열 배치는 사내 CM 실출력(2026-12-28)."""

from pathlib import Path

import pytest

from pbx_ops.cm_sat.analyzer import analyze_texts
from pbx_ops.cm_sat.parsers import aesvcs
from pbx_ops.cm_sat.summary import item_summaries
from pbx_ops.report_fill import fields, planner, review

VOICE = "             Voice System name:            \n"
LINK_HEAD = ("Srvr/  AE Services     Remote IP        Remote  Local Node      Msgs    Msgs  \n"
             "Link   Server                           Port                    Sent    Rcvd  \n\n")
CTI_HEAD = ("CTI   Version  Mnt   AE Services      Service       Msgs     Msgs   \n"
            "Link           Busy  Server           State         Sent     Rcvd   \n\n")
IF_HEAD = ("Local Node        Enabled?  Number of     Status   \n"
           "                            Connections            \n\n")
ROW1 = "01/01  aes-a                            50001   procr           10      12    \n                       192.0.2.11      \n"
ROW2 = "02/01  aes-b                            50002   procr           20      22    \n                       192.0.2.12      \n"
CTI1 = "1     8        no    aes-a            established   15       15     \n"
CTI2 = "2     8        no    aes-b            established   15       15     \n"
PROCR = "procr             yes       2             listening   \n"


def link(*rows):
    return "status_aes_link.txt", VOICE + LINK_HEAD + "".join(rows) + "\n\n"


def cti(*rows):
    return "status_aes_cti.txt", VOICE + CTI_HEAD + "".join(rows) + "\n\n"


def iface(*rows):
    return "status_aes_interface.txt", VOICE + IF_HEAD + "".join(rows) + "\n\n"


GOOD = [link(ROW1, ROW2), cti(CTI1, CTI2), iface(PROCR)]


def items(*texts):
    return {i.command: i for i in item_summaries(analyze_texts(list(texts)))}


def test_real_samples_are_ok():
    real = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "real"
    names = ["status_aes_link.txt", "status_aes_cti.txt", "status_aes_interface.txt"]
    texts = [(n, (real / n).read_text(encoding="utf-8")) for n in names]
    r = analyze_texts(texts)
    assert [len(r.parsed[c].records) for c in aesvcs.COMMANDS] == [2, 2, 1]
    assert not any(p.unparsed for p in r.parsed.values())
    assert {i.status for i in items(*texts).values()} == {"OK"}


def test_normal_screens_are_ok():
    r = analyze_texts(GOOD)
    assert [(x["server"], x["ip"]) for x in r.parsed[aesvcs.LINK].records] == [("aes-a", "192.0.2.11"), ("aes-b", "192.0.2.12")]
    assert not r.findings and not any(p.unparsed for p in r.parsed.values())
    assert {c: i.status for c, i in items(*GOOD).items()} == dict.fromkeys(aesvcs.COMMANDS, "OK")


@pytest.mark.parametrize("echo", ["status aes link", "status aesvcs link"])
def test_collected_screen_with_command_line_title_and_two_pages(echo):
    page = lambda n, row: f"{echo}          Page   {n}\n\n                 AE SERVICES LINK STATUS\n\n{LINK_HEAD}{row}\n"  # noqa: E731
    p = analyze_texts([("a", page(1, ROW1) + page(2, ROW2))]).parsed[aesvcs.LINK]
    assert len(p.records) == 2 and not p.unparsed


def test_command_abbreviations():
    keys = [aesvcs.command_key(a) for a in ("link", "li", "cti-link", "cti", "interface", "inter", "", "xyz")]
    assert keys == [aesvcs.LINK] * 2 + [aesvcs.CTI] * 2 + [aesvcs.INTERFACE] * 2 + [None] * 2


@pytest.mark.parametrize("row", ["2              no                     down          0        0      \n",
                                 "2     8        no    aes-b            down          0        0      \n",
                                 "2     8        yes   aes-b            established   15       15     \n"])
def test_cti_trouble(row):
    assert items(cti(CTI1, row))[aesvcs.CTI].status == "확인필요"


def test_unknown_line_is_not_ok():
    assert items(cti(CTI1, "?? something new\n"))[aesvcs.CTI].status == "확인필요"


def test_no_link_is_not_ok():
    it = items(link())[aesvcs.LINK]
    assert it.status == "확인필요" and "하나도 없음" in it.detail


def test_interface_trouble_and_unused_interface():
    assert items(iface(PROCR.replace("listening", "down     ")))[aesvcs.INTERFACE].status == "확인필요"
    assert items(iface(PROCR.replace("yes", "no ")))[aesvcs.INTERFACE].status == "확인필요"
    assert items(iface(PROCR, "clan-1            no        0             \n"))[aesvcs.INTERFACE].status == "OK"


# ---------- 보고서 행

@pytest.fixture
def tpl(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "점검내역"
    for col, v in zip("CDEFGH", ["*", "Item", "Description", "Commend", "Status", "Remark"]):
        ws[f"{col}13"] = v
    for r, cmd in {41: "#test aes link N", 42: "#test cti-link N", 43: "#test cdr-link primary, #status cdr-link"}.items():
        ws[f"C{r}"], ws[f"D{r}"], ws[f"F{r}"] = "A", f"항목 {r}", cmd
    p = tmp_path / "t.xlsx"
    wb.save(p)
    return str(p)


def props(tpl, *texts):
    return {p.coord: p for p in review.build(planner.plan_report(tpl, list(texts)), fields.scan(tpl))}


def test_rows_ok(tpl):
    by = props(tpl, *GOOD)
    assert [(by[c].category, by[c].choice) for c in ("G41", "G42")] == [(review.AUTO, "OK")] * 2
    assert by["G43"].category == review.MANUAL


@pytest.mark.parametrize("texts, why", [
    ([link(ROW1), cti(CTI1, CTI2), iface(PROCR)], "aes-b"),  # 끊긴 AES 는 link 목록에서 빠진다
    ([link(ROW1), cti(CTI1), iface(PROCR)], "1/2"),
    ([link(ROW1), cti(CTI1, "2     8        no                     down          0        0\n"), iface(PROCR.replace("2 ", "1 "))], "down"),
    ([link(ROW1, ROW2), iface(PROCR)], "status aes cti 결과가 없어"),
    ([iface(PROCR)], "status aes link 결과가 없어"),
])
def test_aes_row_blank_unless_everything_confirmed(tpl, texts, why):
    p = props(tpl, *texts)["G41"]
    assert (p.category, p.choice) == (review.CHECK, None)
    assert any(why in e for e in p.evidence)


def test_cti_row_blank_when_down(tpl):
    p = props(tpl, cti(CTI1, "2              no                     down          0        0\n"))["G42"]
    assert (p.category, p.choice) == (review.CHECK, None)
