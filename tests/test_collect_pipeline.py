"""collect --analyze --template: 수집 → 분석 → 보고서 한 번에 (가상 sunt 장비로 시험)."""

from datetime import datetime

import pytest

from pbx_ops.collect import cli as collect_cli
from pbx_ops.collect import pipeline
from pbx_ops.collect.config import parse_config
from pbx_ops.collect.runner import collect
from pbx_ops.collect.transport import FakeTransport
from sunt_fake import FakeSuntChannel
from test_report_fill import template  # noqa: F401  (양식 fixture 재사용)

openpyxl = pytest.importorskip("openpyxl")

CONFIG = """
[site]
name = lab
host = 192.0.2.10
username = inspector
[sat]
commands =
    list station
    list nothing-here
[shell]
commands =
    df -h
"""
WHEN = datetime(2026, 12, 10, 18, 30)


def _collect(tmp_path, config=CONFIG):
    t = FakeTransport(FakeSuntChannel(), {"df -h": "Filesystem Size\n/dev/sda1 64G\n"})
    return collect(parse_config(config), t, tmp_path, now=WHEN, log=lambda m: None)


def test_sat_texts_only_screen_files(tmp_path):
    res = _collect(tmp_path)
    assert [p.name for p in res.sat_texts()] == ["list_station.txt"]  # 원문 로그·셸·실패 명령 제외


def test_pipeline_analysis_and_report(tmp_path, template):  # noqa: F811
    res = _collect(tmp_path)
    post = pipeline.run(res, analyze=True, template=str(template))
    assert post.ok
    assert post.analysis == res.out_dir / "analysis.md"
    assert "list station" in post.analysis.read_text(encoding="utf-8")
    assert post.report == res.out_dir / "점검보고서_20261210.xlsx"
    ws = openpyxl.load_workbook(post.report)["점검내역"]
    assert ws["G50"].value is None  # 내선 행: 등록 목록을 수집하지 않아 비움
    assert ws["G30"].value is None  # display alarms 는 수집 안 했으니 그대로
    assert ws["H10"].value == "2026-12-10"  # 점검 일자 = 수집 날짜
    assert any("보고서:" in m and "칸" in m for m in post.messages)


def test_pipeline_check_mark_and_custom_output(tmp_path, template):  # noqa: F811
    res = _collect(tmp_path)
    dest = tmp_path / "결과.xlsx"
    post = pipeline.run(res, template=str(template), report_out=str(dest), mark="check")
    assert post.report == dest and post.analysis is None
    assert openpyxl.load_workbook(dest)["점검내역"]["G50"].value is None


def test_pipeline_no_sat_results(tmp_path, template):  # noqa: F811
    res = _collect(tmp_path, CONFIG.replace("    list station\n", ""))
    post = pipeline.run(res, analyze=True, template=str(template))
    assert not post.ok and post.report is None
    assert "SAT 결과가 없습니다" in post.messages[0]


def test_pipeline_bad_sheet(tmp_path, template):  # noqa: F811
    wb = openpyxl.load_workbook(template)
    wb["점검내역"].title = "다른시트"
    wb.save(template)
    post = pipeline.run(_collect(tmp_path), template=str(template))
    assert not post.ok and post.report is None


def _write_config(tmp_path, text=CONFIG):
    p = tmp_path / "site.ini"
    p.write_text(text, encoding="utf-8")
    return p


def test_cli_end_to_end(tmp_path, template, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setenv("LAB_PW", "x")
    monkeypatch.setattr(collect_cli, "ParamikoTransport",
                        lambda *a, **k: FakeTransport(FakeSuntChannel(), {"df -h": "ok"}))
    cfg = _write_config(tmp_path, CONFIG.replace("    list nothing-here\n", ""))
    code = collect_cli.main(["--config", str(cfg), "--password-env", "LAB_PW", "--out", str(tmp_path / "out"),
                             "--analyze", "--template", str(template)])
    printed = capsys.readouterr().out
    assert code == 0, printed
    outs = list((tmp_path / "out" / "lab").iterdir())
    assert len(outs) == 1
    names = {p.name for p in outs[0].iterdir()}
    assert {"analysis.md", "list_station.txt", "manifest.json"} <= names
    assert any(n.startswith("점검보고서_") for n in names)
    assert "분석:" in printed and "보고서:" in printed


def test_cli_missing_template_stops_before_connect(tmp_path, monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError("접속하면 안 됨")

    monkeypatch.setattr(collect_cli, "ParamikoTransport", boom)
    monkeypatch.setenv("LAB_PW", "x")
    code = collect_cli.main(["--config", str(_write_config(tmp_path)), "--password-env", "LAB_PW",
                             "--template", str(tmp_path / "없음.xlsx")])
    assert code == 2
    assert "양식 파일이 없습니다" in capsys.readouterr().err


def test_analysis_json_and_cert_item(tmp_path):
    import json

    from test_certs import _cert_shell

    shell = _cert_shell(["Jan 1 00:00:00 2030"] * 4 + ["Feb 15 08:00:00 2027"] + ["Jan 1 00:00:00 2030"] * 2)
    cfg = parse_config(CONFIG.replace("    df -h", "    tlscertmanage -l").replace("    list nothing-here\n", ""))
    res = collect(cfg, FakeTransport(FakeSuntChannel(), shell), tmp_path, now=WHEN, log=lambda m: None)
    post = pipeline.run(res, analyze=True)
    assert post.ok and post.analysis_json == res.out_dir / "analysis.json"
    data = json.loads(post.analysis_json.read_text(encoding="utf-8"))
    status = {i["item"]: i["status"] for i in data["items"]}
    assert status == {"내선": "확인필요", "인증서": "확인필요"}
    md = post.analysis.read_text(encoding="utf-8")
    assert "| 인증서 | tlscertmanage -l + openssl | 확인필요 |" in md


def test_analysis_with_only_certs(tmp_path):
    from test_certs import _cert_shell

    shell = _cert_shell(["Jan 1 00:00:00 2030"] * 7)
    cfg = parse_config("[site]\nname = lab\nhost = 192.0.2.10\nusername = inspector\n"
                       "[shell]\ncommands =\n    tlscertmanage -l\n")
    res = collect(cfg, FakeTransport(FakeSuntChannel(), shell), tmp_path, now=WHEN, log=lambda m: None)
    post = pipeline.run(res, analyze=True)
    assert post.ok and "| 인증서 |" in post.analysis.read_text(encoding="utf-8")
