"""화면(GUI) 연기 시험: 화면 없는 환경이면 건너뜀. 기능 로직은 기존 명령 시험이 담당."""

import os
from pathlib import Path

import pytest

tk = pytest.importorskip("tkinter")

ROOT = Path(__file__).resolve().parents[1]


def test_run_cli_captures_output_and_exit_code():
    from pbx_ops.gui.app import run_cli
    from pbx_ops.cm_sat import cli as sat_cli

    code, text = run_cli(sat_cli.main, [str(ROOT / "samples/cm_sat/virtual/status_trunk.txt"), "--format", "text"])
    assert code == 0 and "status trunk" in text
    code, text = run_cli(sat_cli.main, ["--no-such-option"])
    assert code == 2 and "usage" in text.lower()


def _app():
    from pbx_ops.gui.app import App

    try:
        return App()
    except tk.TclError:
        pytest.skip("화면(display) 없음")


def test_tabs_and_inspect_flow():
    app = _app()
    try:
        assert len(app.nb.tabs()) == 4
        app.inspect.add_files([str(ROOT / "samples/cm_sat/virtual/status_trunk.txt")])
        assert "트렁크" in app.inspect.out.get()
        app.holiday.holidays.set(str(ROOT / "samples/holiday/kr_2027.txt"))
        app.holiday.run()
        assert "holiday-table" in app.holiday.out.get()
        app.vmpatch.file.add([str(ROOT / "samples/vmpatch/virtual/install_vm.py")])
        assert app.vmpatch.out.get().strip()
    finally:
        app.root.destroy()
