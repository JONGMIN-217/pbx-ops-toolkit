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
        assert [app.nb.tab(t, "text").strip() for t in app.nb.tabs()] == ["자동 수집", "정기점검", "holiday-table", "VM 배포"]
        app.inspect.add_files([str(ROOT / "samples/cm_sat/virtual/status_trunk.txt")])
        assert app.inspect.table.rows()[0][:4] == ("CM", "트렁크", "status trunk", "확인필요")
        app.holiday.holidays.set(str(ROOT / "samples/holiday/kr_2027.txt"))
        app.holiday.run()
        from_file = app.holiday.out.get()
        assert "holiday-table" in from_file
        # 파일 없이 내장 연도 + 추가 휴일
        app.holiday.holidays.set("")
        app.holiday.year.set("2027")
        app.holiday.run()
        assert app.holiday.out.get() == from_file
        app.holiday.extra.insert("1.0", "2027-06-03 임시공휴일\n")
        app.holiday.run()
        assert "임시공휴일" in app.holiday.out.get()
        app.vmpatch.file.add([str(ROOT / "samples/vmpatch/virtual/install_vm.py")])
        assert app.vmpatch.out.get().strip()
    finally:
        app.root.destroy()


def test_inspect_table_rows_and_detail():
    app = _app()
    try:
        real = ROOT / "samples/cm_sat/real"
        app.inspect.add_files([str(real / n) for n in
                               ("list_station.txt", "list_registered_ip_stations.txt", "status_trunk_80.txt")])
        rows = app.inspect.table.rows()
        status = {r[2]: r[3] for r in rows}
        assert status == {"list station": "확인필요", "list registered-ip-stations": "OK", "status trunk": "OK"}
        # 처음 확인필요 항목(내선)이 자동 선택되고 상세에 미등록 단말이 보임
        assert app.inspect.table.tree.selection() == ("0",)
        assert "미등록" in app.inspect.out.get() and "[확인필요] 내선" in app.inspect.out.get()
        app.inspect.table.select(2)
        app.inspect.table._selected()
        assert "이상 내역 없음" in app.inspect.out.get()
        assert "확인필요 1개" in app.status_text()
    finally:
        app.root.destroy()


def test_collect_tab_site_list(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    app = _app()
    try:
        tab = app.collect
        assert tab.site_box.cget("values") in ("", ()) and "등록된 사이트가 없습니다" in tab.site_note.cget("text")
        from pbx_ops.collect import sites
        from pbx_ops.gui.app import SiteDialog

        dlg = SiteDialog(tab, sites.SiteForm(), on_save=tab._save_site)
        dlg.vars["name"].set("lab-1")
        dlg.solutions.cm.vars["host"].set("192.0.2.10")
        dlg.solutions.cm.vars["username"].set("inspector")
        assert dlg.cycle.get() == "매월"
        dlg.cycle.set("분기")
        dlg.save()
        assert sites.load("lab-1", tab.sites_dir).cycle == "quarterly"
        assert tab.site.get() == "lab-1" and tab.config.get().endswith("lab-1.ini")
        assert tab.solutions.rows[""].login.host == "192.0.2.10"
        # 오류는 창에 표시하고 저장 안 함
        dlg2 = SiteDialog(tab, sites.SiteForm(name="lab-2", host="192.0.2.11", username="x",
                                              sat_commands=["change station 1"]), on_save=tab._save_site)
        dlg2.save()
        assert "change" in dlg2.error.cget("text")
        assert list(sites.list_sites(tab.sites_dir)) == ["lab-1"]
        dlg2.destroy()
    finally:
        app.root.destroy()


def test_inspect_cycle_changes_backup_row(tmp_path):
    from datetime import date
    p = tmp_path / "ls.txt"
    p.write_text("-rw-rw-r-- 1 dadmin susers 1 Jan  1 01:00 xln_CMHOST_010000_20260101.tar.gz\n", encoding="utf-8")
    app = _app()
    try:
        tab = app.inspect
        assert tab.cycle.get() == "매월"
        tab.add_files([str(p)])
        # 2026-01-01 백업: 오늘(2026-12 이후) 기준 매월 3개월 지남, 분기 6개월도 지남
        assert tab.view.items[0].status == "확인필요" and "매월" in tab.view.items[0].detail
        tab.cycle.set("분기")
        tab.analyze()
        assert "분기" in tab.view.items[0].detail
    finally:
        app.root.destroy()


def test_inspect_site_sets_astra_list(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from pathlib import Path

    from pbx_ops.collect import sites

    app = _app()
    try:
        sites.save(sites.SiteForm(name="lab-1", host="192.0.2.10", username="x", cycle="quarterly",
                                  astra_zero_ok="ham, dbproxy, alink, stats, qator"), app.collect.sites_dir)
        tab = app.inspect
        real = Path(__file__).resolve().parent.parent / "samples" / "astra" / "real" / "astramprc.txt"
        tab.add_files([str(real)])
        assert tab.view.items[0].status == "확인필요"
        tab._refresh_sites()
        assert "lab-1" in tab.site_box.cget("values")
        tab.pick_site("lab-1")
        assert tab.cycle.get() == "분기" and tab.view.items[0].status == "OK"
    finally:
        app.root.destroy()


def test_vm_deploy_tab_check():
    app = _app()
    try:
        tab = app.vmdeploy.check
        for k, v in {"ip": "192.0.2.31", "gateway": "192.0.2.1", "dns": "0.0.0.0", "host_ip": "192.0.2.20",
                     "peer_ip": "192.0.2.20", "bridge": "br0", "disk_gb": "100"}.items():
            tab.vars[k].set(v)
        tab.product.set("smgr")
        tab.ip_text.insert("1.0", "br0  UP  192.0.2.20/24\n")
        checks = tab.run()
        rows = [tab.tree.item(i, "values") for i in tab.tree.get_children()]
        assert rows[0][0] == "오류"  # 오류가 맨 위
        assert {r[1] for r in rows if r[0] == "오류"} == {"DNS", "이중화 상대 IP"}
        assert "오류 2건" in tab.summary.cget("text") and len(rows) == len(checks)
    finally:
        app.root.destroy()


def test_app_without_tkdnd_library(monkeypatch):
    """tkdnd 로드 실패(RuntimeError)여도 창은 뜨고 끌어다 놓기만 꺼진다."""
    from pbx_ops.gui import app as app_mod

    class FakeDnD:
        @staticmethod
        def _require(root):
            raise RuntimeError("Unable to load tkdnd library.")

    monkeypatch.setattr(app_mod, "TkinterDnD", FakeDnD)
    monkeypatch.setattr(app_mod, "DND_FILES", "DND_Files")
    a = _app()
    try:
        assert app_mod._DND_READY is False
        assert app_mod.enable_drop(a.root, lambda files: None) is False
    finally:
        a.root.destroy()


def test_review_dialog_register_and_approve(tmp_path, monkeypatch):
    openpyxl = pytest.importorskip("openpyxl")
    from pbx_ops.report_fill.registry import TemplateStore

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "점검내역"
    for col, v in zip("CDEFGH", ["*", "Item", "Description", "Commend", "Status", "Remark"]):
        ws[f"{col}13"] = v
    ws["C22"], ws["D22"], ws["F22"] = "A", "Health", "#status health"
    ws["C17"], ws["D17"], ws["F17"] = "A", "FAN", "NA"
    tpl = tmp_path / "t.xlsx"
    wb.save(tpl)
    app = _app()
    try:
        app.templates = TemplateStore(tmp_path / "store")
        app.inspect.site.set("사이트1")
        app.inspect.template.set(str(tpl))
        app.inspect.register_template()
        assert "등록 양식 사용" in app.inspect.tpl_note.cget("text")
        app.inspect.add_files([str(ROOT / "samples/cm_sat/real/status_health.txt")])
        out = tmp_path / "out.xlsx"
        monkeypatch.setattr("pbx_ops.gui.review_dialog.filedialog.asksaveasfilename", lambda **k: str(out))
        monkeypatch.setattr("pbx_ops.gui.review_dialog.messagebox.showinfo", lambda *a, **k: None)
        monkeypatch.setattr("pbx_ops.gui.app.messagebox.askyesno", lambda *a, **k: False)
        app.inspect.fill_report()
        dlg = app.inspect.review
        dlg.approve_auto()
        dlg.save()
        got = openpyxl.load_workbook(out)["점검내역"]
        assert got["G22"].value == "OK" and got["G17"].value is None  # 수동 칸은 승인 안 하면 비움
        dlg.destroy()
    finally:
        app.root.destroy()


def test_site_dialog_template_register_rename_delete(tmp_path, monkeypatch):
    openpyxl = pytest.importorskip("openpyxl")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "점검내역"
    for col, v in zip("CDEFGH", ["*", "Item", "Description", "Commend", "Status", "Remark"]):
        ws[f"{col}13"] = v
    ws["C22"], ws["F22"] = "A", "#status health"
    tpl = tmp_path / "양식.xlsx"
    wb.save(tpl)
    app = _app()
    try:
        from pbx_ops.collect import sites
        from pbx_ops.gui.app import SiteDialog

        tab = app.collect
        monkeypatch.setattr("pbx_ops.gui.app.filedialog.askopenfilename", lambda **k: str(tpl))
        dlg = SiteDialog(tab, sites.SiteForm(name="lab-1", host="192.0.2.10", username="u"),
                         on_save=tab._save_site, templates=app.templates)
        assert dlg.tpl_note.cget("text") == "등록한 양식 없음"
        dlg.pick_template()
        dlg.save()
        assert app.templates.has("lab-1") and app.templates.get("lab-1").original_name == "양식.xlsx"
        # 이름을 바꾸면 양식도 따라감
        form = sites.SiteForm.from_config(sites.load("lab-1", tab.sites_dir))
        dlg2 = SiteDialog(tab, form, on_save=lambda f, s: tab._save_site(f, s, old_name="lab-1"),
                          templates=app.templates, old_name="lab-1")
        assert "양식.xlsx" in dlg2.tpl_note.cget("text")
        dlg2.vars["name"].set("lab-9")
        dlg2.save()
        assert app.templates.has("lab-9") and not app.templates.has("lab-1")
        assert app.templates.get("lab-9").original_name == "양식.xlsx"
        # 정기점검 탭에서 그 사이트를 고르면 등록 양식 사용
        app.inspect.pick_site("lab-9")
        assert "등록 양식 사용" in app.inspect.tpl_note.cget("text")
        # 사이트 삭제 시 양식도
        monkeypatch.setattr("pbx_ops.gui.app.messagebox.askyesno", lambda *a, **k: True)
        tab.site.set("lab-9")
        tab.delete_site()
        assert not app.templates.has("lab-9")
    finally:
        app.root.destroy()


def test_collect_progress_is_shown():
    app = _app()
    try:
        tab = app.collect
        for msg in ("트렁크 그룹 1/40", "[sat] status trunk 1"):
            tab._q.put(("log", msg))
        tab._poll()
        assert "트렁크 그룹 1/40\n[sat] status trunk 1" in tab.out.get()
    finally:
        app.root.destroy()


def _saved_run(root, site, stamp="20261228_0940", stopped=False):
    """자동 수집이 남긴 것과 같은 폴더 (G450 성공 + AES 실패)."""
    import json

    d = root / site / stamp
    d.mkdir(parents=True)
    (d / "g450_gw1.txt").write_text((ROOT / "samples/g450/real/show_system_mgc_faults.txt").read_text(encoding="utf-8"),
                                    encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps({
        "site": site, "collected_at": f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}T09:40:00", "stopped": stopped,
        "commands": [{"kind": "device", "device": "G450 gw1", "command": "show system", "ok": True,
                      "files": ["g450_gw1.txt"], "error": ""},
                     {"kind": "device", "device": "AES aes1", "command": "statapp", "ok": False,
                      "files": [], "error": "로그인 실패"}]}), encoding="utf-8")
    return d


def test_inspect_loads_latest_collection_of_site(tmp_path, monkeypatch):
    from pbx_ops.collect import sites

    monkeypatch.setenv("APPDATA", str(tmp_path / "app"))
    app = _app()
    try:
        tab, out = app.inspect, tmp_path / "out"
        app.collect.outdir.set(str(out))
        for n in ("site-a", "site-b"):
            sites.save(sites.SiteForm(name=n, host="192.0.2.10", username="u", cycle="quarterly"), app.collect.sites_dir)
        _saved_run(out, "site-a", "20261201_0940")
        _saved_run(out, "site-a", "20261215_0940")
        _saved_run(out, "site-a", "20261220_0940", stopped=True)  # 중지한 수집은 쓰지 않음
        tab.pick_site("site-a")
        assert [Path(f).parent.name for f in tab.files.files] == ["20261215_0940"]
        assert tab.date.get() == "2026-12-15" and tab.cycle.get() == "분기"
        rows = {r[1]: r for r in tab.table.rows()}
        assert rows["G450 장비 (G450-002)"][3] == "OK"
        assert rows["수집 실패 (AES aes1)"][3:] == ("확인필요", "로그인 실패")
        # 다른 사이트로 바꾸면 앞 사이트 결과는 빠진다
        tab.pick_site("site-b")
        assert tab.files.files == [] and tab.table.rows() == [] and tab.run is None
        # 직접 넣은 파일은 건드리지 않고, 자동으로 섞지도 않는다
        mine = str(ROOT / "samples/cm_sat/real/status_trunk_80.txt")
        tab.add_files([mine])
        tab.pick_site("site-a")
        assert tab.files.files == [mine] and tab.run is None
    finally:
        app.root.destroy()


def test_result_from_another_version_is_marked(tmp_path, monkeypatch):
    import json

    from pbx_ops import __version__
    from pbx_ops.collect import runs

    monkeypatch.setenv("APPDATA", str(tmp_path))
    folder = _saved_run(tmp_path, "site-a")
    app = _app()
    try:
        tab = app.inspect
        assert __version__ in app.root.title()
        tab.load_run(runs.load(folder))
        assert "버전 모름" in tab.run_note.cget("text") and "다시 하세요" in tab.run_note.cget("text")
        data = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        data["tool"] = f"pbx-ops {__version__}"
        (folder / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
        tab.load_run(runs.load(folder))
        assert f"버전 {__version__}" in tab.run_note.cget("text") and "다시" not in tab.run_note.cget("text")
    finally:
        app.root.destroy()


def test_collect_done_fills_inspect_tab(tmp_path, monkeypatch):
    from pbx_ops.collect import runs, sites

    monkeypatch.setenv("APPDATA", str(tmp_path / "app"))
    app = _app()
    try:
        tab = app.collect
        sites.save(sites.SiteForm(name="site-a", host="192.0.2.10", username="u"), tab.sites_dir)
        tab._q.put(("done", "저장", runs.load(_saved_run(tmp_path, "site-a"))))
        tab._poll()
        assert app.nb.select() == str(app.inspect)
        assert app.inspect.site.get() == "site-a" and app.inspect.date.get() == "2026-12-28"
        # 중지한 수집은 정기점검 탭을 바꾸지 않는다
        app.show(tab)
        tab._q.put(("done", "중지함", runs.load(_saved_run(tmp_path, "site-a", "20261229_0940", stopped=True))))
        tab._poll()
        assert app.nb.select() == str(tab) and app.inspect.date.get() == "2026-12-28"
        assert str(tab.stop_btn.cget("state")) == "disabled"
    finally:
        app.root.destroy()


def _fake_vault(monkeypatch):
    """윈도우 암호화 대신 뒤집기 (저장 흐름만 시험. 실제 암호화는 test_vault.py 가 윈도우에서)."""
    from pbx_ops.collect import vault

    monkeypatch.setattr(vault, "available", lambda: True)
    monkeypatch.setattr(vault, "protect", lambda b: b[::-1])
    monkeypatch.setattr(vault, "unprotect", lambda b: b[::-1])


def test_each_solution_has_its_own_password(tmp_path, monkeypatch):
    from pbx_ops.collect import sites
    from pbx_ops.gui.app import SiteDialog

    monkeypatch.setenv("APPDATA", str(tmp_path))
    _fake_vault(monkeypatch)
    asked, got = [], []
    monkeypatch.setattr("pbx_ops.gui.app.messagebox.showinfo", lambda *a, **k: asked.append(a[1]))
    monkeypatch.setattr("pbx_ops.gui.app.messagebox.showerror", lambda *a, **k: asked.append(a[1]))
    app = _app()
    try:
        tab = app.collect
        monkeypatch.setattr(tab, "_worker", lambda *a: got.append(a))
        dlg = SiteDialog(tab, sites.SiteForm(name="lab-1", host="192.0.2.10", username="u"), on_save=tab._save_site)
        ed = dlg.solutions
        ed.cm.vars["password"].set("cm-pw")
        ed.cm.vars["pin"].set("739154")
        auto = ed.add("auto")
        assert ed.add("auto") is auto
        dlg.save()
        assert "G450 자동 찾기" in dlg.error.cget("text")
        auto.vars["username"].set("gwuser")
        auto.vars["password"].set("gw-pw")
        aes, extra = ed.add("aes"), ed.add("aes")
        assert (aes.get("name"), extra.get("name")) == ("aes1", "aes2")
        ed.remove(extra)
        aes.vars["host"].set("192.0.2.30")
        aes.vars["username"].set("u")
        dlg.save()
        cfg = sites.load("lab-1", tab.sites_dir)
        assert cfg.gateway_user == "gwuser" and [(d.type, d.name, d.port) for d in cfg.devices] == [("aes", "aes1", 22)]
        rows = tab.solutions.rows
        assert list(rows) == ["", "gateways", "aes1"] and rows["gateways"].password.get() == "gw-pw"
        # 계정이 CM 과 같아도 비밀번호를 물려쓰지 않는다
        tab.start()
        assert "AES aes1" in asked[-1] and "CM" not in asked[-1] and not got
        rows["aes1"].password.set("aes-pw")
        rows[""].on.set(False)
        tab.start()
        assert "CM 과 함께" in asked[-1] and not got
        rows["gateways"].on.set(False)
        tab.start()
        for _ in range(100):
            if got:
                break
            app.root.after(10)
        assert got[0][1] == {"aes1": ("aes-pw", "")} and got[0][3] == {"aes1"}
        assert rows["aes1"].state.get() == "대기" and rows[""].state.get() == ""
        tab._q.put(("state", "aes1", "완료"))
        tab._q.put(("done", "", None))
        tab._poll()
        assert rows["aes1"].state.get() == "완료"
        ini = (tab.sites_dir / "lab-1.ini").read_text(encoding="utf-8")
        assert not any(x in ini for x in ("cm-pw", "gw-pw", "739154"))
    finally:
        app.root.destroy()
    app = _app()  # 다시 켜도 채워져 있다
    try:
        tab = app.collect
        assert tab.solutions.secrets() == {"": ("cm-pw", "739154"), "gateways": ("gw-pw", ""), "aes1": ("aes-pw", "")}
        monkeypatch.setattr("pbx_ops.gui.app.messagebox.askyesno", lambda *a, **k: True)
        tab.delete_site()
        assert list(tab.sites_dir.iterdir()) == [] and tab.solutions.rows == {}
    finally:
        app.root.destroy()


def test_reveal_button_shows_then_hides(tmp_path, monkeypatch):
    from pbx_ops.collect import sites, vault
    from pbx_ops.gui import solutions
    from pbx_ops.gui.app import SiteDialog

    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(vault, "available", lambda: False)
    monkeypatch.setattr(solutions, "SHOW_MS", 50)
    app = _app()

    def marks(button):
        return {str(e.cget("show")) for e in button.entries}

    try:
        tab = app.collect
        form = sites.SiteForm(name="a", host="192.0.2.10", username="u", gateway_user="g")
        sites.save(form, tab.sites_dir)
        tab.refresh_sites("a")
        dlg = SiteDialog(tab, form, on_save=tab._save_site)
        for button in (tab.solutions.reveal, dlg.solutions.reveal):
            assert len(button.entries) == 3 and marks(button) == {"●"}  # CM 비밀번호·PIN, G450 비밀번호
            button.toggle()
            assert marks(button) == {""}
            button.toggle()
            assert marks(button) == {"●"}
            button.toggle()
            app.root.after(120, lambda: app.root.quit())
            app.root.mainloop()
            assert marks(button) == {"●"} and not button.shown
        button.toggle()
        row = dlg.solutions.add("aes")
        assert marks(button) == {""}
        dlg.solutions.remove(row)
        dlg.destroy()  # 보이는 채로 닫아도 오류 없음
    finally:
        app.root.destroy()


def test_passwords_are_kept_per_site(tmp_path, monkeypatch):
    from pbx_ops.collect import sites, vault

    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(vault, "available", lambda: False)
    app = _app()
    try:
        tab = app.collect
        for n in ("a", "b"):
            sites.save(sites.SiteForm(name=n, host="192.0.2.10", username="u"), tab.sites_dir)
        tab.refresh_sites("a")
        tab.solutions.rows[""].password.set("pw-a")
        tab.pick_site("b")
        assert tab.solutions.rows[""].password.get() == ""
        tab.pick_site("a")
        assert tab.solutions.rows[""].password.get() == "pw-a"
        assert not list(tab.sites_dir.glob("*.secrets"))
    finally:
        app.root.destroy()


def test_site_dialog_shows_commands_of_every_solution(tmp_path, monkeypatch):
    from pbx_ops.collect import sites, vault
    from pbx_ops.collect.devices import PROFILES
    from pbx_ops.gui.app import SiteDialog

    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(vault, "available", lambda: False)
    app = _app()
    try:
        form = sites.SiteForm(name="a", host="192.0.2.10", username="u", sat_commands=["list station"], shell_commands=["df -h"])
        saved = []
        dlg = SiteDialog(app.collect, form, on_save=lambda *a: saved.append(a))
        tabs = dlg.commands
        assert [tabs.tab(t, "text") for t in tabs.tabs()] == ["CM (Active)"] + [p.label for p in PROFILES.values()]
        for tab_id, profile in zip(tabs.tabs()[1:], PROFILES.values()):
            shown = [w.cget("text") for w in tabs.nametowidget(tab_id).winfo_children()]
            assert "\n".join(profile.commands) in shown
        row = dlg.solutions.add("cm2")
        assert dlg.solutions.add("cm2") is row  # 한 대만
        row.vars["host"].set("192.0.2.11")
        row.vars["username"].set("u2")
        row.vars["pin"].set("1234")
        got = dlg.form()
        assert (got.sat_commands, got.shell_commands) == (["list station"], ["df -h"])
        assert [(d.name, d.type) for d in got.devices] == [("cm2", "cm2")]
        assert dlg.solutions.secrets()["cm2"] == ("", "1234")
        dlg.destroy()
    finally:
        app.root.destroy()


def test_missing_default_commands_are_added(tmp_path, monkeypatch):
    from pbx_ops.collect import sites
    from pbx_ops.gui.app import SiteDialog

    monkeypatch.setenv("APPDATA", str(tmp_path))
    app = _app()
    try:
        old = ["list station", "status trunk 7", "Display  Time"]
        dlg = SiteDialog(app.collect, sites.SiteForm(name="a", host="192.0.2.10", username="u", sat_commands=old),
                         on_save=app.collect._save_site)
        dlg.commands.add_defaults()
        dlg.commands.add_defaults()  # 두 번 눌러도 겹치지 않음
        got = dlg.sat.get("1.0", "end").split("\n")
        assert got[:3] == old and "status aes link" in got and "display time" not in got
        assert len([c for c in got if c == "status aes cti"]) == 1
    finally:
        app.root.destroy()
