"""CM 백업 폴더 목록(ls -l) → 최근 백업 날짜."""

from datetime import datetime

from pbx_ops.collect import backup, safety
from pbx_ops.collect.config import parse_config
from pbx_ops.collect.pipeline import run as pipeline_run
from pbx_ops.collect.runner import collect
from pbx_ops.collect.transport import FakeTransport, ScriptedChannel
from pbx_ops.gui.model import build_view

# 사내 CM 출력과 같은 모양 (호스트 이름·크기는 가상)
LISTING = """total 155052
-rw-rw-r-- 1 dadmin susers 157603840 Nov 18 19:22 02.0.229.0-28351.tar
drwxr-xr-x 2 root   root           6 Dec  6  2023 avaya
-rw-rw-r-- 1 dadmin susers      1336 Nov 18 20:36 SystemManagerCA-chain.pem
-rw-rw-r-- 1 dadmin susers    382604 Nov 19 01:51 xln_CMHOST_101847_20261119.tar.gz
-rw-rw-r-- 1 dadmin susers    386401 Nov 30 21:31 xln_CMHOST_132744_20261201.tar.gz
-rw-rw-r-- 1 dadmin susers    382893 Nov 30 22:58 xln_CMHOST_145719_20261201.tar.gz
"""
NOW = datetime(2026, 12, 11, 23, 30)


def test_parse_listing_uses_filename_date():
    files = backup.parse_listing(LISTING)
    assert [f.name for f in files][-1] == "xln_CMHOST_145719_20261201.tar.gz"
    assert files[-1].when == datetime(2026, 12, 1, 14, 57, 19)
    assert backup.looks_like_listing(LISTING)
    assert not backup.looks_like_listing("xln_CMHOST_145719_20261201.tar.gz")  # ls 형식 아님


def test_item_summary():
    it = backup.item_summary(LISTING, NOW)
    assert (it.item, it.status, it.count) == ("백업", "OK", 3)
    assert it.detail == "최근 백업 2026-12-01 (10일 전), 백업 파일 3개 (매월 점검 기준 3개월 이내)"
    empty = backup.item_summary("total 0\n", NOW)
    assert empty.status == "확인필요" and "백업 파일" in empty.detail


def test_listing_command_allowed():
    assert safety.check_shell(backup.LIST_COMMAND) == backup.LIST_COMMAND


def test_gui_view_shows_backup_row(tmp_path):
    p = tmp_path / "shell_ls_l_var_home_ftp_pub.txt"
    p.write_text(LISTING, encoding="utf-8")
    v = build_view([str(p)], now=NOW)
    assert v.rows() == [("CM", "백업", "ls -l /var/home/ftp/pub/", "OK", "최근 백업 2026-12-01 (10일 전), 백업 파일 3개 (매월 점검 기준 3개월 이내)")]
    assert "이상 내역 없음" in v.detail_text(0)


def test_collect_analyze_includes_backup(tmp_path):
    cfg = parse_config("[site]\nname = lab\nhost = 192.0.2.10\nusername = inspector\n"
                       "[shell]\ncommands =\n    ls -l /var/home/ftp/pub/\n")
    t = FakeTransport(ScriptedChannel("", {}), {backup.LIST_COMMAND: LISTING})
    res = collect(cfg, t, tmp_path, now=NOW, log=lambda m: None)
    post = pipeline_run(res, analyze=True)
    assert post.ok
    assert "| 백업 | ls -l /var/home/ftp/pub/ | OK | 최근 백업 2026-12-01 (10일 전), 백업 파일 3개 (매월 점검 기준 3개월 이내)" in post.analysis.read_text(encoding="utf-8")


def test_cycle_thresholds():
    # 마지막 백업 2026-12-01: 매월 점검은 2027-03-01 까지 OK, 다음 날부터 확인필요
    assert backup.item_summary(LISTING, datetime(2027, 3, 1)).status == "OK"
    late = backup.item_summary(LISTING, datetime(2027, 3, 2))
    assert late.status == "확인필요" and "매월 점검 기준 3개월 지남" in late.detail
    # 분기 점검은 6개월
    assert backup.item_summary(LISTING, datetime(2027, 3, 2), "quarterly").status == "OK"
    assert backup.item_summary(LISTING, datetime(2027, 6, 2), "분기").status == "확인필요"


def test_add_months_end_of_month():
    from datetime import date
    assert backup.add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)
    assert backup.add_months(date(2026, 8, 31), 6) == date(2027, 2, 28)


def test_config_cycle():
    base = "[site]\nname = lab\nhost = 192.0.2.10\nusername = inspector\n{}[shell]\ncommands =\n    df -h\n"
    assert parse_config(base.format("")).cycle == "monthly"
    assert parse_config(base.format("cycle = 분기\n")).cycle == "quarterly"
    import pytest
    from pbx_ops.collect.config import ConfigError
    with pytest.raises(ConfigError):
        parse_config(base.format("cycle = yearly\n"))


def test_gui_view_cycle(tmp_path):
    p = tmp_path / "ls.txt"
    p.write_text(LISTING, encoding="utf-8")
    later = datetime(2027, 4, 1)
    assert build_view([str(p)], now=later).rows()[0][3] == "확인필요"
    assert build_view([str(p)], now=later, cycle="quarterly").rows()[0][3] == "OK"
