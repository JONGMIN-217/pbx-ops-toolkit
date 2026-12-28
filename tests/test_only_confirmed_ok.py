"""확인한 정상만 OK (사용자 2026-12-28). 실패·미해석·판정 기준 없음은 OK 로 보이지 않는다."""

from datetime import datetime

import pytest

from pbx_ops.gui.model import build_view

NOW = datetime(2026, 12, 28)


def _rows(tmp_path, **files):
    paths = []
    for name, text in files.items():
        p = tmp_path / f"{name}.txt"
        p.write_text(text, encoding="utf-8")
        paths.append(str(p))
    return build_view(paths, NOW)


@pytest.mark.parametrize("name, text, status", [
    ("shell_statapp", "\n[stderr]\nbash: statapp: command not found\n", "확인필요"),
    ("shell_statapp", "", "확인필요"),
    ("shell_statapp", "Watchdog  17/17 UP\n", "판정 안 함"),
    ("shell_server", "SERVER STATUS\nMode: Active\n", "판정 안 함"),
    ("g450_x", "GW(super)# show faults\n% Invalid input\nGW(super)#\n", "판정 안 함"),
    ("aes_x", "[c@a ~]$ swversion\nApplication Enablement Services\nVersion: 10.2\n[c@a ~]$\n", "확인필요"),
    ("res", "[c@a ~]$ free -h\n??\n[c@a ~]$ df -h\nFilesystem Size Used Avail Use% Mounted on\n"
            "/dev/sda1 10G 1G 9G 10% /\n[c@a ~]$\n", "확인필요"),
])
def test_not_confirmed_is_never_ok(tmp_path, name, text, status):
    v = _rows(tmp_path, **{name: text})
    assert [i.status for i in v.items] == [status]


def test_unjudged_row_shows_its_output(tmp_path):
    v = _rows(tmp_path, shell_server="SERVER STATUS\nMode: Active\n")
    assert "Mode: Active" in v.detail_text(0)
    assert v.summary_line() == "항목 1개 중 확인필요 0개, 판정 안 함 1개"
