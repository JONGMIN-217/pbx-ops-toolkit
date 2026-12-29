"""PBX 점검 도구 화면 (tkinter, 표준 라이브러리).

  pbx-ops-gui.exe 더블클릭, 또는  python -m pbx_ops.gui

탭: 자동 수집 / 정기점검 / holiday-table / VM 배포(스크립트 수정 + 배포 전 검사).
기능은 기존 명령(sat, holiday, report, collect, vmpatch)을 그대로 호출하고 화면만 씌운다.
파일 끌어다 놓기는 tkinterdnd2 가 있을 때만 (exe 에는 포함). 없으면 [파일 선택] 버튼만.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import io
import os
import queue
import re
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .. import __version__, version_label
# PyInstaller 가 찾을 수 있게 정적 import
from ..cm_sat.summary import CHECK, UNJUDGED
from ..cm_sat import cli as sat_cli
from ..holiday import builtin as holiday_builtin
from ..holiday import cli as holiday_cli
from ..report_fill import cli as report_cli  # noqa: F401  (exe 에 CLI 포함)
from ..report_fill import fields as report_fields
from ..report_fill import planner as report_planner
from ..report_fill import review as report_review
from ..report_fill.registry import RegistryError, TemplateStore
from ..textio import read_text_any
from ..collect import sites
from ..collect.config import load_config
from ..deploycheck import core as deploy
from ..vmpatch import cli as vmpatch_cli
from ..collect import backup, runs
from ..collect import vault
from ..collect.devices import CM_LOGIN, STANDBY, Device
from .model import COLUMNS, InspectionView, build_view
from .review_dialog import ReviewDialog
from .solutions import CommandTabs, Secrets, SolutionEditor, SolutionRuns

CYCLE_LABELS = {k: v[0] for k, v in backup.CYCLES.items()}  # monthly → 매월
NO_SITE = "(선택 안 함)"

try:  # 선택 의존성: 파일 끌어다 놓기
    from tkinterdnd2 import DND_FILES, TkinterDnD  # type: ignore
except Exception:  # pragma: no cover - 환경에 따라
    DND_FILES = TkinterDnD = None

_DND_READY = False  # tkdnd 가 실제로 로드됐을 때만 True (App 이 설정)


def _make_root() -> tk.Tk:
    """창을 만들고 끌어다 놓기(tkdnd)를 켠다. tkdnd 로드에 실패하면 일반 창 그대로 사용."""
    global _DND_READY
    root = tk.Tk()
    _DND_READY = False
    if TkinterDnD is not None:
        try:
            TkinterDnD._require(root)
            _DND_READY = True
        except Exception:  # tkdnd 라이브러리를 못 찾는 PC 등 → [파일 선택] 버튼만
            pass
    return root


TEXT_TYPES = [("텍스트", "*.txt *.log *.csv"), ("모든 파일", "*.*")]


# ---------------------------------------------------------------- 공통 도우미

def run_cli(main, argv: list[str]) -> tuple[int, str]:
    """기존 명령의 main(argv) 를 호출하고 (종료코드, 화면 출력) 을 돌려준다."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            code = main(argv)
        except SystemExit as e:  # argparse 오류
            code = e.code if isinstance(e.code, int) else 1
        except Exception as e:  # 화면이 죽지 않게
            buf.write(f"\n오류: {type(e).__name__}: {e}\n")
            code = 1
    return int(code or 0), buf.getvalue()


def split_drop(root: tk.Misc, data: str) -> list[str]:
    """끌어다 놓은 파일 목록 문자열({공백 있는 경로} 포함)을 경로 목록으로."""
    try:
        return [p for p in root.tk.splitlist(data) if p]
    except tk.TclError:
        return [data]


def enable_drop(widget: tk.Widget, on_files) -> bool:
    if DND_FILES is None or not _DND_READY or not hasattr(widget, "drop_target_register"):
        return False
    widget.drop_target_register(DND_FILES)
    widget.dnd_bind("<<Drop>>", lambda e: on_files(split_drop(widget, e.data)))
    return True


class OutputBox(ttk.Frame):
    """결과 표시 칸 + [복사] [저장]."""

    def __init__(self, master, height: int = 14):
        super().__init__(master)
        self.text = tk.Text(self, height=height, wrap="none", font=("Consolas", 10))
        ys = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        xs = ttk.Scrollbar(self, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.text.tag_configure("bad", foreground="#c62828")
        self.text.tag_configure("good", foreground="#1a7f37")

    def set(self, content: str) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        for word, tag in (("확인필요", "bad"), ("경고", "bad"), ("심각", "bad"), ("OK", "good")):
            start = "1.0"
            while True:
                pos = self.text.search(word, start, "end")
                if not pos:
                    break
                end = f"{pos}+{len(word)}c"
                self.text.tag_add(tag, pos, end)
                start = end

    def get(self) -> str:
        return self.text.get("1.0", "end-1c")

    def copy(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self.get())

    def save(self, default_name: str) -> None:
        path = filedialog.asksaveasfilename(initialfile=default_name, defaultextension=".txt",
                                            filetypes=[("텍스트", "*.txt"), ("모든 파일", "*.*")])
        if path:
            Path(path).write_text(self.get(), encoding="utf-8")


class FileList(ttk.Frame):
    """끌어다 놓기 칸 + 불러온 파일 목록."""

    def __init__(self, master, prompt: str, multiple: bool = True, on_change=None):
        super().__init__(master)
        self.multiple = multiple
        self.on_change = on_change
        self.files: list[str] = []
        self.drop = tk.Label(self, text=prompt, relief="groove", bd=2, bg="#f5f9ff", fg="#334",
                             height=3, cursor="hand2")
        self.drop.pack(fill="x")
        self.drop.bind("<Button-1>", lambda e: self.browse())
        if not enable_drop(self.drop, self.add):
            self.drop.configure(text=prompt.split("(")[0].strip() + "  →  여기를 눌러 파일 선택")
        row = ttk.Frame(self)
        row.pack(fill="x", pady=(4, 0))
        ttk.Label(row, text="불러온 파일:").pack(side="left")
        self.label = ttk.Label(row, text="없음", foreground="#333")
        self.label.pack(side="left", padx=4)
        ttk.Button(row, text="모두 지우기", command=self.clear).pack(side="right")
        ttk.Button(row, text="파일 선택…", command=self.browse).pack(side="right", padx=4)

    def browse(self) -> None:
        if self.multiple:
            paths = filedialog.askopenfilenames(filetypes=TEXT_TYPES)
        else:
            p = filedialog.askopenfilename(filetypes=TEXT_TYPES)
            paths = [p] if p else []
        self.add(list(paths))

    def add(self, paths: list[str]) -> None:
        paths = [p for p in paths if p and os.path.isfile(p)]
        if not paths:
            return
        if self.multiple:
            self.files += [p for p in paths if p not in self.files]
        else:
            self.files = paths[:1]
        self._refresh()

    def replace(self, paths: list[str]) -> None:
        self.files = [p for p in paths if os.path.isfile(p)]
        self._refresh()

    def clear(self) -> None:
        self.files = []
        self._refresh()

    def _refresh(self) -> None:
        self.label.configure(text=",  ".join(Path(p).name for p in self.files) or "없음")
        if self.on_change:
            self.on_change()


def path_row(master, label: str, var: tk.StringVar, filetypes, save: bool = False) -> ttk.Frame:
    row = ttk.Frame(master)
    ttk.Label(row, text=label, width=16).pack(side="left")
    ttk.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True)

    def pick():
        p = (filedialog.asksaveasfilename if save else filedialog.askopenfilename)(filetypes=filetypes)
        if p:
            var.set(p)

    ttk.Button(row, text="찾기…", command=pick).pack(side="left", padx=4)
    return row


class ResultTable(ttk.Frame):
    """항목별 결과 표 (솔루션 / 항목 / 명령 / 상태 / 확인 내용). 확인필요는 빨간 글씨."""

    WIDTHS = (85, 175, 170, 80, 390)

    def __init__(self, master, on_select=None):
        super().__init__(master)
        self.on_select = on_select
        self.tree = ttk.Treeview(self, columns=COLUMNS, show="headings", height=7, selectmode="browse")
        for col, w in zip(COLUMNS, self.WIDTHS):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w, anchor="center" if col == "상태" else "w", stretch=col == "확인 내용")
        self.tree.tag_configure("bad", foreground="#c62828")
        self.tree.tag_configure("good", foreground="#1a7f37")
        self.tree.tag_configure("skip", foreground="#9a6700")
        ys = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", self._selected)
        self.tree.bind("<Double-1>", self._selected)

    def set_rows(self, rows) -> None:
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(rows):
            self.tree.insert("", "end", iid=str(i), values=row, tags=({"OK": "good", UNJUDGED: "skip"}.get(row[COLUMNS.index("상태")], "bad"),))

    def rows(self) -> list[tuple]:
        return [tuple(self.tree.item(i, "values")) for i in self.tree.get_children()]

    def select(self, index: int) -> None:
        iid = str(index)
        if self.tree.exists(iid):
            self.tree.selection_set(iid)
            self.tree.see(iid)

    def _selected(self, _event=None) -> None:
        sel = self.tree.selection()
        if sel and self.on_select:
            self.on_select(int(sel[0]))


# ---------------------------------------------------------------- 탭 1: 정기점검

class InspectTab(ttk.Frame):
    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self.files = FileList(self, "아래에서 사이트를 고르면 최근 자동 수집 결과를 불러옵니다. ASA 출력 파일은 여기에 끌어다 놓으세요",
                              on_change=self.analyze)
        self.files.pack(fill="x")
        # 사이트(선택): 고르면 점검 주기·Astra '0이어도 되는 프로세스'를 사이트 설정에서 가져옴
        srow = ttk.Frame(self)
        srow.pack(fill="x", pady=(6, 0))
        ttk.Label(srow, text="사이트 (선택)", width=16).pack(side="left")
        self.site = tk.StringVar(value=NO_SITE)
        self.site_box = ttk.Combobox(srow, textvariable=self.site, width=20, state="readonly",
                                     postcommand=self._refresh_sites)
        self.site_box.pack(side="left")
        self.site_box.bind("<<ComboboxSelected>>", lambda _e: self.pick_site(self.site.get()))
        ttk.Label(srow, text="   Astra 0이어도 되는 프로세스").pack(side="left")
        self.astra_ok = tk.StringVar()
        ttk.Button(srow, text="수집 결과 열기…", command=self.browse_run).pack(side="right")
        self.run: runs.Run | None = None  # 화면에 불러온 자동 수집 결과
        self.run_note = ttk.Label(self, text="", foreground="#1a5fb4")
        self.run_note.pack(anchor="w")
        ent = ttk.Entry(srow, textvariable=self.astra_ok, width=24)
        ent.pack(side="left", padx=(2, 0))
        ent.bind("<Return>", lambda _e: self.analyze())
        ent.bind("<FocusOut>", lambda _e: self.analyze())
        self.view = InspectionView()
        self.table = ResultTable(self, on_select=self.show_detail)
        self.table.pack(fill="both", expand=True, pady=(8, 4))
        ttk.Label(self, text="항목을 고르면 아래에 상세 내역이 나옵니다 (더블클릭도 가능)",
                  foreground="#666").pack(anchor="w")
        self.out = OutputBox(self, height=8)
        self.out.pack(fill="both", expand=True, pady=(2, 8))

        self.template = tk.StringVar()
        self.date = tk.StringVar(value=_dt.date.today().isoformat())
        self.mark = tk.StringVar(value="OK")
        trow = path_row(self, "점검 보고서 양식", self.template, [("엑셀", "*.xlsx")])
        trow.pack(fill="x")
        ttk.Button(trow, text="사이트에 등록", command=self.register_template).pack(side="left")
        self.tpl_note = ttk.Label(self, text="", foreground="#1a5fb4")
        self.tpl_note.pack(anchor="w")
        opt = ttk.Frame(self)
        opt.pack(fill="x", pady=4)
        ttk.Label(opt, text="점검 일자", width=16).pack(side="left")
        ttk.Entry(opt, textvariable=self.date, width=14).pack(side="left")
        ttk.Label(opt, text="   이상 없음 표시").pack(side="left")
        ttk.Combobox(opt, textvariable=self.mark, values=["OK", "✓"], width=5, state="readonly").pack(side="left")
        # 점검 주기: 백업 확인 기준 (매월 3개월 / 분기 6개월)
        self.cycle = tk.StringVar(value=CYCLE_LABELS[backup.DEFAULT_CYCLE])
        ttk.Label(opt, text="   점검 주기").pack(side="left")
        cyc = ttk.Combobox(opt, textvariable=self.cycle, values=list(CYCLE_LABELS.values()), width=6, state="readonly")
        cyc.pack(side="left")
        cyc.bind("<<ComboboxSelected>>", lambda _e: self.analyze())
        btns = ttk.Frame(self)
        btns.pack(fill="x")
        ttk.Button(btns, text="보고서 입력 승인…", command=self.fill_report).pack(side="left")
        ttk.Button(btns, text="결과 표 엑셀(csv) 저장", command=self.save_csv).pack(side="left", padx=6)
        ttk.Button(btns, text="결과 전체 복사", command=self.copy_all).pack(side="left")

    def _refresh_sites(self) -> None:
        self.site_box.configure(values=[NO_SITE] + list(sites.list_sites(self.app.collect.sites_dir)))

    # ---------------------------------------------------------------- 자동 수집 결과
    def load_run(self, run: runs.Run) -> None:
        """수집 결과로 화면을 채운다: 사이트(양식·주기), 파일, 점검 일자."""
        if run.site in sites.list_sites(self.app.collect.sites_dir):
            self._apply_site(run.site)
        else:
            self._apply_site(NO_SITE)
        self.run = run
        self.date.set(run.when.date().isoformat())
        note = f"자동 수집 결과 사용: {run.site} {run.when:%Y-%m-%d %H:%M}, 버전 {run.version or '모름'} 로 수집"
        if run.version != __version__:
            note += f"  ※ 지금 프로그램({__version__})과 다른 버전의 결과입니다. 자동 수집을 다시 하세요."
        if run.failures:
            note += f"  (실패한 명령 {len(run.failures)}개는 표에 '수집 실패'로 표시)"
        self.run_note.configure(text=note)
        self.files.replace(run.files)

    def browse_run(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.app.collect.outdir.get())
        if not folder:
            return
        run = runs.load(folder)
        if run is None or not run.files:
            messagebox.showinfo("정기점검", "자동 수집 결과 폴더(날짜_시각)를 골라 주세요.")
            return
        self.load_run(run)

    def pick_site(self, name: str) -> None:
        """사이트를 고르면 설정과 함께 가장 최근 자동 수집 결과를 불러온다. 직접 넣은 파일이 있으면 그대로 둔다."""
        if self.run is not None and self.run.site != name:
            self._drop_run()  # 다른 사이트의 결과가 섞이지 않게
        latest = None
        if not self.files.files and name and name != NO_SITE:
            latest = runs.latest(self.app.collect.outdir.get(), name)
        if latest is not None:
            self.load_run(latest)
            return
        self._apply_site(name)
        self.analyze()

    def _drop_run(self) -> None:
        mine = set(self.run.files)
        self.run = None
        self.run_note.configure(text="")
        self.date.set(_dt.date.today().isoformat())
        self.files.replace([f for f in self.files.files if f not in mine])

    def _apply_site(self, name: str) -> None:
        """사이트 설정의 점검 주기·Astra 목록을 화면 값으로. (선택 안 함)이면 그대로 둠."""
        self.site.set(name)
        if name and name != NO_SITE:
            try:
                cfg = sites.load(name, self.app.collect.sites_dir)
            except Exception as e:
                self.app.status(f"사이트 설정 오류: {e}")
                return
            self.cycle.set(CYCLE_LABELS.get(cfg.cycle, self.cycle.get()))
            self.astra_ok.set(", ".join(cfg.astra_zero_ok))
        self._show_registered()

    # ---------------------------------------------------------------- 사이트 양식 (등록 양식은 수정 불가)
    def _registered(self):
        name = self.site.get()
        if not name or name == NO_SITE:
            return None
        try:
            return self.app.templates.get(name)
        except RegistryError:
            return None

    def _show_registered(self) -> None:
        reg = self._registered()
        self.tpl_note.configure(text=f"등록 양식 사용: {reg.original_name} (등록 {reg.registered_at[:10]}, 입력 칸 {reg.field_count}개)"
                                if reg else "")

    def register_template(self) -> None:
        name = self.site.get()
        tpl = self.template.get().strip()
        if not name or name == NO_SITE:
            messagebox.showinfo("양식 등록", "먼저 사이트를 고르세요 (자동 수집 탭에서 사이트 추가).")
            return
        if not tpl or not os.path.isfile(tpl):
            messagebox.showinfo("양식 등록", "등록할 점검 보고서 양식(xlsx)을 골라 주세요.")
            return
        replace = self._registered() is not None
        if replace and not messagebox.askyesno("양식 등록", f"'{name}' 에 등록한 양식이 있습니다. 바꿀까요?"):
            return
        try:
            reg = self.app.templates.register(name, tpl, replace=replace)
        except RegistryError as e:
            messagebox.showerror("양식 등록", str(e))
            return
        self._show_registered()
        self.app.status(f"'{name}' 양식 등록: 입력 칸 {reg.field_count}개 (등록 양식은 고치지 않음)")

    def copy_all(self) -> None:
        """항목별 요약 + 이상 표 전체(글자)를 클립보드로."""
        if not self.files.files:
            return
        _, text = run_cli(sat_cli.main, list(self.files.files) + ["--format", "text"])
        self.clipboard_clear()
        self.clipboard_append(text)
        self.app.status("결과 전체를 복사했습니다.")

    def add_files(self, paths: list[str]) -> None:
        self.files.add(paths)

    def analyze(self) -> None:
        if not self.files.files:
            self.run = None
            self.run_note.configure(text="")
            self.view = InspectionView()
            self.table.set_rows([])
            self.out.set("")
            self.app.status("파일을 넣으면 바로 분석합니다.")
            return
        try:
            self.view = build_view(list(self.files.files), cycle=backup.normalize_cycle(self.cycle.get()),
                                   astra_zero_ok=self.astra_ok.get(), now=self.run.when if self.run else None,
                                   failures=self.run.failures if self.run else ())
        except Exception as e:  # 화면이 죽지 않게
            self.view = InspectionView(errors=[f"분석 오류: {type(e).__name__}: {e}"])
        self.table.set_rows(self.view.rows())
        extra = self.view.errors + [f"참고: {n}" for n in self.view.notes]
        order = [it.status for it in self.view.items]
        first_bad = next((order.index(s) for s in (CHECK, UNJUDGED) if s in order), 0 if order else -1)
        if first_bad >= 0:
            self.table.select(first_bad)
            self.show_detail(first_bad)
        else:
            self.out.set("\n".join(extra) or "인식한 출력이 없습니다.")
        if extra and first_bad >= 0:
            self.out.set(self.out.get() + "\n\n" + "\n".join(extra))
        self.app.status(f"파일 {len(self.files.files)}개 분석: {self.view.summary_line()}")

    def show_detail(self, index: int) -> None:
        self.out.set(self.view.detail_text(index))

    def save_csv(self) -> None:
        if not self.files.files:
            return
        path = filedialog.asksaveasfilename(initialfile="점검결과.csv", defaultextension=".csv",
                                            filetypes=[("CSV", "*.csv")])
        if path:
            code, text = run_cli(sat_cli.main, list(self.files.files) + ["--format", "csv", "-o", path])
            self.app.status(text.strip().splitlines()[-1] if text.strip() else f"종료코드 {code}")

    def report_template(self) -> str | None:
        """등록 양식(지문 확인) 우선, 없으면 고른 파일."""
        if self._registered() is not None:
            try:
                return str(self.app.templates.checked_path(self.site.get()))
            except RegistryError as e:
                messagebox.showerror("정기점검", str(e))
                return None
        tpl = self.template.get().strip()
        if not tpl or not os.path.isfile(tpl):
            messagebox.showinfo("정기점검", "점검 보고서 양식(xlsx)을 고르거나, 사이트에 양식을 등록해 주세요.")
            return None
        return tpl

    def build_review(self, tpl: str):
        texts = [(Path(f).name, read_text_any(f)) for f in self.files.files]
        mark = "✓" if self.mark.get() == "✓" else "OK"
        plan = report_planner.plan_report(tpl, texts, mark, False, self.date.get().strip() or None,
                                          self.astra_ok.get().strip())
        found = report_fields.scan(tpl)
        return plan, report_review.build(plan, found, mark), report_fields.allowed(found)

    def fill_report(self) -> None:
        if not self.files.files:
            messagebox.showinfo("정기점검", "먼저 출력 파일을 넣어 주세요.")
            return
        tpl = self.report_template()
        if tpl is None:
            return
        try:
            plan, props, allowed = self.build_review(tpl)
        except (report_planner.PlanError, OSError) as e:
            messagebox.showerror("정기점검", str(e))
            return
        site = self.site.get() if self.site.get() != NO_SITE else Path(tpl).stem
        default = f"{site}_정기점검_{self.date.get().strip() or '작성'}.xlsx"

        def done(out: str, n: int) -> None:
            self.out.set(self.out.get() + f"\n\n--- 보고서 ---\n승인한 {n}칸을 넣어 저장: {out}")
            self.app.status(f"보고서 저장: {out} ({n}칸)")
            if messagebox.askyesno("정기점검", "보고서를 저장했습니다. 열까요?"):
                open_path(out)

        self.review = ReviewDialog(self, tpl, props, allowed, default, on_done=done)


# ---------------------------------------------------------------- 탭 2: holiday-table

class HolidayTab(ttk.Frame):
    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        years = [str(y) for y in holiday_builtin.available_years()]
        self.year = tk.StringVar(value=years[-1] if years else "")
        yrow = ttk.Frame(self)
        yrow.pack(fill="x")
        ttk.Label(yrow, text="공휴일 연도", width=16).pack(side="left")
        ttk.Combobox(yrow, textvariable=self.year, values=years, width=8, state="readonly").pack(side="left")
        ttk.Label(yrow, text="  프로그램에 들어 있는 공휴일 목록 (공식 월력요항 확인본)",
                  foreground="#666").pack(side="left")
        self.holidays = tk.StringVar()
        path_row(self, "또는 목록 파일", self.holidays, TEXT_TYPES).pack(fill="x", pady=(4, 0))
        ttk.Label(self, text="파일을 고르면 위 연도 대신 파일을 씁니다. 형식: 2027-01-01 신정 (한 줄에 하나)",
                  foreground="#666").pack(anchor="w")
        erow = ttk.Frame(self)
        erow.pack(fill="x", pady=(4, 6))
        ttk.Label(erow, text="추가 휴일", width=16).pack(side="left", anchor="n")
        self.extra = tk.Text(erow, height=3, width=50)
        self.extra.pack(side="left", fill="x", expand=True)
        ttk.Label(erow, text=" 임시공휴일·회사 휴무\n 예) 2027-06-03 임시공휴일", foreground="#666",
                  justify="left").pack(side="left", anchor="n")
        self.current = FileList(self, "현재 테이블(display holiday-table N, ASA 저장 파일)을 끌어다 놓으면 "
                                      "줄별 작업을 보여 줍니다", multiple=False, on_change=self.run)
        self.current.pack(fill="x")
        opt = ttk.Frame(self)
        opt.pack(fill="x", pady=6)
        self.bridge = tk.BooleanVar(value=True)
        self.desc = tk.BooleanVar(value=False)
        self.max_entries = tk.StringVar(value="15")
        ttk.Checkbutton(opt, text="주말 낀 연휴 묶기", variable=self.bridge).pack(side="left")
        ttk.Checkbutton(opt, text="설명 칸 넣기(영문)", variable=self.desc).pack(side="left", padx=10)
        ttk.Label(opt, text="최대 줄 수").pack(side="left")
        ttk.Spinbox(opt, from_=1, to=30, textvariable=self.max_entries, width=4).pack(side="left")
        ttk.Button(opt, text="만들기", command=self.run).pack(side="left", padx=10)
        self.out = OutputBox(self)
        self.out.pack(fill="both", expand=True)
        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=(6, 0))
        ttk.Button(btns, text="결과 복사", command=self.out.copy).pack(side="left")
        ttk.Button(btns, text="텍스트로 저장", command=lambda: self.out.save("holiday-table.txt")).pack(side="left",
                                                                                                    padx=6)

    def extra_lines(self) -> list[str]:
        return [ln.strip() for ln in self.extra.get("1.0", "end").splitlines()
                if ln.strip() and not ln.strip().startswith("#")]

    def run(self) -> None:
        src = self.holidays.get().strip()
        if src:
            argv = [src]
        elif self.year.get():
            argv = ["--year", self.year.get()]
        else:
            self.app.status("공휴일 연도를 고르거나 목록 파일을 골라 주세요.")
            return
        for line in self.extra_lines():
            argv += ["--extra", line]
        argv += ["--max-entries", self.max_entries.get() or "15"]
        if not self.bridge.get():
            argv.append("--no-bridge")
        if self.desc.get():
            argv.append("--desc")
        if self.current.files:
            argv += ["--current", self.current.files[0]]
        code, text = run_cli(holiday_cli.main, argv)
        self.out.set(text)
        self.app.status("holiday-table 완료" if code == 0 else f"holiday-table: 확인 필요 (종료코드 {code})")


# ---------------------------------------------------------------- 탭 3: 자동 수집

class SiteDialog(tk.Toplevel):
    """사이트 추가·수정 창. 비밀번호는 설정 파일에 쓰지 않고 on_save 로 따로 넘긴다."""

    FIELDS = (("name", "사이트 이름 (영문·숫자·-_)"), ("shell_port", "CM 셸 포트"))

    def __init__(self, master, form: "sites.SiteForm", on_save, templates: TemplateStore | None = None,
                 old_name: str | None = None, secrets: Secrets | None = None):
        super().__init__(master)
        self.title("사이트 설정")
        self.transient(master.winfo_toplevel())
        self.on_save = on_save
        self.templates, self.old_name = templates, old_name
        self.tpl_file: str | None = None  # 저장할 때 등록할 양식 파일
        self.tpl_remove = False
        self.vars: dict[str, tk.StringVar] = {}
        box = ttk.Frame(self, padding=10)
        box.pack(fill="both", expand=True)
        for r, (key, label) in enumerate(self.FIELDS):
            ttk.Label(box, text=label).grid(row=r, column=0, sticky="w", pady=2)
            var = tk.StringVar(value=getattr(form, key))
            ttk.Entry(box, textvariable=var, width=32).grid(row=r, column=1, sticky="we", pady=2)
            self.vars[key] = var
        r = len(self.FIELDS)
        ttk.Label(box, text="점검 주기 (백업 기준)").grid(row=r, column=0, sticky="w", pady=2)
        self.cycle = tk.StringVar(value=CYCLE_LABELS.get(form.cycle, CYCLE_LABELS[backup.DEFAULT_CYCLE]))
        ttk.Combobox(box, textvariable=self.cycle, values=list(CYCLE_LABELS.values()), width=8,
                     state="readonly").grid(row=r, column=1, sticky="w", pady=2)
        r += 1
        ttk.Label(box, text="Astra 0이어도 되는 프로세스").grid(row=r, column=0, sticky="w", pady=2)
        self.astra_ok = tk.StringVar(value=form.astra_zero_ok)
        ttk.Entry(box, textvariable=self.astra_ok, width=32).grid(row=r, column=1, sticky="we", pady=2)
        r += 1
        if templates is not None:
            ttk.Label(box, text="점검 문서 양식").grid(row=r, column=0, sticky="w", pady=2)
            trow = ttk.Frame(box)
            trow.grid(row=r, column=1, sticky="we", pady=2)
            self.tpl_note = ttk.Label(trow, text="", foreground="#1a5fb4")
            self.tpl_note.pack(side="left")
            ttk.Button(trow, text="등록 해제", command=self.unregister).pack(side="right")
            ttk.Button(trow, text="양식 파일 선택…", command=self.pick_template).pack(side="right", padx=4)
            self._tpl_text()
            r += 1
        ttk.Label(box, text="솔루션별 접속 정보").grid(row=r, column=0, sticky="nw", pady=(8, 2))
        self.solutions = SolutionEditor(box, form, secrets)
        self.solutions.grid(row=r, column=1, sticky="w", pady=(8, 2))
        r += 1
        ttk.Label(box, text="솔루션별 실행 명령").grid(row=r, column=0, sticky="nw", pady=(8, 2))
        self.commands = CommandTabs(box, form.sat_commands, form.shell_commands)
        self.commands.grid(row=r, column=1, sticky="nsew", pady=(8, 2))
        self.sat, self.shell = self.commands.sat, self.commands.shell
        box.rowconfigure(r, weight=1)
        ttk.Label(box, text="조회 명령만 저장됩니다 (list/display/status, 허용된 셸 명령). 비밀번호·PIN 은 윈도우 암호화로 이 PC 에만 저장합니다.",
                  foreground="#666").grid(row=r + 1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.error = ttk.Label(box, text="", foreground="#c62828")
        self.error.grid(row=r + 2, column=0, columnspan=2, sticky="w")
        btns = ttk.Frame(box)
        btns.grid(row=r + 3, column=0, columnspan=2, sticky="e", pady=(6, 0))
        ttk.Button(btns, text="저장", command=self.save).pack(side="left")
        ttk.Button(btns, text="취소", command=self.destroy).pack(side="left", padx=4)
        box.columnconfigure(1, weight=1)

    def form(self) -> "sites.SiteForm":
        def lines(t: tk.Text) -> list[str]:
            return [ln.strip() for ln in t.get("1.0", "end").splitlines() if ln.strip()]

        v = {k: var.get() for k, var in self.vars.items()}
        form = sites.SiteForm(name=v["name"], shell_port=v["shell_port"], sat_commands=lines(self.sat),
                              shell_commands=lines(self.shell), cycle=backup.normalize_cycle(self.cycle.get()),
                              astra_zero_ok=self.astra_ok.get())
        self.solutions.fill(form)
        return form

    # ---- 점검 문서 양식 (등록 양식은 고치지 않음, 저장 버튼을 눌러야 반영)
    def _tpl_text(self) -> None:
        if self.tpl_remove:
            text = "저장하면 등록을 해제합니다"
        elif self.tpl_file:
            text = f"저장하면 등록: {Path(self.tpl_file).name}"
        elif self.old_name and self.templates.has(self.old_name):
            reg = self.templates.get(self.old_name)
            text = f"{reg.original_name} (등록 {reg.registered_at[:10]}, 입력 칸 {reg.field_count}개)"
        else:
            text = "등록한 양식 없음"
        self.tpl_note.configure(text=text)

    def pick_template(self) -> None:
        p = filedialog.askopenfilename(parent=self, filetypes=[("엑셀", "*.xlsx")])
        if p:
            self.tpl_file, self.tpl_remove = p, False
            self._tpl_text()

    def unregister(self) -> None:
        self.tpl_file, self.tpl_remove = None, True
        self._tpl_text()

    def apply_template(self, name: str) -> str | None:
        """사이트 저장 뒤 양식 등록·해제·이름 따라 옮기기. 실패하면 오류 문구."""
        if self.templates is None:
            return None
        try:
            if self.old_name and self.old_name != name and self.templates.has(self.old_name):
                if self.tpl_remove or self.tpl_file:
                    self.templates.remove(self.old_name)
                else:
                    self.templates.rename(self.old_name, name)
            if self.tpl_remove and self.templates.has(name):
                self.templates.remove(name)
            if self.tpl_file:
                self.templates.register(name, self.tpl_file, replace=True)
        except RegistryError as e:
            return f"양식: {e}"
        return None

    def save(self) -> None:
        err = self.solutions.problem()
        if err:
            self.error.configure(text=err)
            return
        form = self.form()
        err = self.on_save(form, self.solutions.secrets())
        if not err:
            err = self.apply_template(form.name.strip())
        if err:
            self.error.configure(text=err)
        else:
            self.destroy()


class CollectTab(ttk.Frame):
    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self.config = tk.StringVar()
        self.outdir = tk.StringVar(value=str(Path.home() / "Documents" / "pbx-ops"))
        self.site = tk.StringVar()
        srow = ttk.Frame(self)
        srow.pack(fill="x")
        ttk.Label(srow, text="사이트", width=16).pack(side="left")
        self.site_box = ttk.Combobox(srow, textvariable=self.site, state="readonly", width=28)
        self.site_box.pack(side="left")
        self.site_box.bind("<<ComboboxSelected>>", lambda e: self.pick_site(self.site.get()))
        ttk.Button(srow, text="추가", command=self.add_site).pack(side="left", padx=(6, 0))
        ttk.Button(srow, text="수정", command=self.edit_site).pack(side="left", padx=4)
        ttk.Button(srow, text="삭제", command=self.delete_site).pack(side="left")
        ttk.Button(srow, text="설정 파일 직접 선택…", command=self._pick_ini).pack(side="right")
        self.site_note = ttk.Label(self, text="", foreground="#666")
        self.site_note.pack(anchor="w", pady=(2, 0))
        self.sites_dir = sites.default_dir()
        self.solutions = SolutionRuns(self)  # 솔루션마다 한 줄 (사이트마다 다시 만듦)
        self.solutions.pack(anchor="w", pady=4)
        ttk.Label(self, text="비밀번호·PIN 은 윈도우 암호화로 이 PC 에만 저장합니다 (같은 윈도우 계정에서만 풀림). PIN 을 안 묻는 계정은 빈칸.",
                  foreground="#666").pack(anchor="w", pady=(0, 4))
        self._shown = ""  # 표에 보이는 설정 파일
        self._running = ""  # 수집 중인 설정 파일
        self._secrets: dict[str, Secrets] = {}  # 설정 파일별 비밀번호 (켜져 있는 동안)
        row2 = ttk.Frame(self)
        row2.pack(fill="x")
        ttk.Label(row2, text="저장 폴더", width=16).pack(side="left")
        ttk.Entry(row2, textvariable=self.outdir).pack(side="left", fill="x", expand=True)
        ttk.Button(row2, text="찾기…", command=self._pick_dir).pack(side="left", padx=4)
        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=6)
        self.start_btn = ttk.Button(btns, text="점검 시작", command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(btns, text="중지", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=(6, 0))
        self._stop = threading.Event()
        ttk.Button(btns, text="실행할 명령만 보기", command=self.dry_run).pack(side="left", padx=6)
        self.progress = ttk.Progressbar(btns, mode="indeterminate", length=200)
        self.progress.pack(side="left", padx=10)
        self.out = OutputBox(self)
        self.out.pack(fill="both", expand=True)
        self._q: queue.Queue = queue.Queue()
        self.refresh_sites()

    # ---- 사이트 목록 (점검 PC 사용자 폴더, 비밀번호는 vault 가 암호문으로)
    def refresh_sites(self, select: str | None = None) -> None:
        names = list(sites.list_sites(self.sites_dir))
        self.site_box.configure(values=names)
        if select in names:
            self.pick_site(select)
        elif names and self.site.get() not in names:
            self.pick_site(names[0])
        elif not names:
            self.site.set("")
            self.config.set("")
            self._show("", [])
            self.site_note.configure(text="등록된 사이트가 없습니다. [추가]로 만드세요 (저장 위치: "
                                          f"{self.sites_dir})")

    def pick_site(self, name: str) -> None:
        path = sites.list_sites(self.sites_dir).get(name)
        if path is None:
            return
        self.site.set(name)
        self.config.set(str(path))
        try:
            cfg = sites.load(name, self.sites_dir)
            self._show(str(path), cfg.logins)
            self.site_note.configure(text=f"솔루션 {len(cfg.logins)}개  ·  CM: SAT 명령 {len(cfg.sat_commands)}개, "
                                          f"셸 명령 {len(cfg.shell_commands)}개  ·  그 외 솔루션의 명령은 [수정] 창에서 볼 수 있습니다")
        except Exception as e:
            self._show("", [])
            self.site_note.configure(text=f"설정 오류: {e}")

    def _show(self, path: str, logins: list) -> None:
        """표를 바꾼다. 앞 사이트에 넣은 비밀번호는 프로그램이 켜져 있는 동안 기억한다."""
        if self._shown:
            self._secrets.setdefault(self._shown, self.solutions.secrets())
        self._shown = path
        self.solutions.show(logins, self._secrets.pop(path, None) or self._load_secrets(path))

    def _load_secrets(self, path: str) -> Secrets:
        if not path or not vault.available():
            return {}
        try:
            return vault.load(path)
        except OSError as e:
            self.app.status(f"저장된 비밀번호를 읽지 못했습니다. 다시 입력해 주세요: {e}")
            return {}

    def _save_secrets(self, path: str, secrets: Secrets) -> None:
        """등록한 사이트만 저장한다 (직접 고른 설정 파일은 기억만)."""
        if not vault.available() or Path(path).parent != self.sites_dir:
            return
        try:
            vault.save(path, secrets)
        except OSError as e:
            self.app.status(f"비밀번호를 저장하지 못했습니다: {e}")

    def _pick_ini(self) -> None:
        p = filedialog.askopenfilename(filetypes=[("설정", "*.ini"), ("모든 파일", "*.*")])
        if p:
            self.site.set("")
            self.config.set(p)
            try:
                self._show(p, load_config(p).logins)
            except (sites.ConfigError, OSError) as e:
                self._show("", [])
                self.site_note.configure(text=f"설정 오류: {e}")
                return
            self.site_note.configure(text=f"직접 고른 설정 파일: {p}")

    def add_site(self) -> None:
        self.dialog = SiteDialog(self, sites.SiteForm(), on_save=self._save_site, templates=self.app.templates)

    def edit_site(self) -> None:
        name = self.site.get()
        if not name:
            messagebox.showinfo("자동 수집", "수정할 사이트를 고르세요.")
            return
        try:
            form = sites.SiteForm.from_config(sites.load(name, self.sites_dir))
        except Exception as e:
            messagebox.showerror("자동 수집", f"설정을 읽을 수 없습니다: {e}")
            return
        self.dialog = SiteDialog(self, form, on_save=lambda f, s: self._save_site(f, s, old_name=name),
                                 templates=self.app.templates, old_name=name, secrets=self.solutions.secrets())

    def _save_site(self, form: "sites.SiteForm", secrets: Secrets | None = None,
                   old_name: str | None = None) -> str | None:
        """저장 성공이면 None, 실패면 화면에 보여 줄 오류 문구."""
        try:
            path = sites.save(form, self.sites_dir, old_name)
        except sites.ConfigError as e:
            return str(e)
        if secrets is not None:
            self._secrets[str(path)] = secrets
            self._save_secrets(str(path), secrets)
        self.refresh_sites(select=path.stem)
        if old_name and old_name != path.stem:
            self._secrets.pop(str(self.sites_dir / f"{old_name}.ini"), None)
        self.app.status(f"사이트 저장: {path.stem}")
        return None

    def delete_site(self) -> None:
        name = self.site.get()
        has_tpl = bool(name) and self.app.templates.has(name)
        extra = "\n등록한 점검 문서 양식도 함께 지웁니다." if has_tpl else ""
        if name and messagebox.askyesno("자동 수집", f"사이트 '{name}' 설정을 지울까요?{extra}"):
            sites.delete(name, self.sites_dir)
            if has_tpl:
                self.app.templates.remove(name)
            self.site.set("")
            self._show("", [])
            self._secrets.pop(str(self.sites_dir / f"{name}.ini"), None)
            self.refresh_sites()

    def _pick_dir(self) -> None:
        d = filedialog.askdirectory()
        if d:
            self.outdir.set(d)

    def dry_run(self) -> None:
        from ..collect import cli as collect_cli

        if not self.config.get():
            self.app.status("사이트를 고르거나 [추가]로 만들어 주세요.")
            return
        _, text = run_cli(collect_cli.main, ["--config", self.config.get(), "--dry-run"])
        self.out.set(text)

    def _confirm_host_key(self, msg: str) -> bool:
        """작업 스레드에서 호출됨 → 화면 스레드에 질문하고 답을 기다린다."""
        ev, ans = threading.Event(), []
        self._q.put(("ask", msg, ev, ans))
        ev.wait()
        return bool(ans and ans[0])

    def start(self) -> None:
        cfg_path = self.config.get().strip()
        if not cfg_path:
            messagebox.showinfo("자동 수집", "사이트를 고르거나 [추가]로 만들어 주세요.")
            return
        try:
            cfg = load_config(cfg_path)
            rows = self.solutions.selected()
            if not rows:
                messagebox.showinfo("자동 수집", "수집할 솔루션을 고르세요.")
                return
            only = {r.login.key for r in rows}
            cfg.select(only)
        except (sites.ConfigError, OSError) as e:
            messagebox.showerror("자동 수집", f"설정 오류: {e}")
            return
        missing = [r.login.label for r in rows if not r.password.get()]
        if missing:
            messagebox.showinfo("자동 수집", f"비밀번호를 입력해 주세요: {', '.join(missing)}\n"
                                         "지금 수집하지 않을 솔루션은 체크를 빼세요.")
            return
        secrets = {k: v for k, v in self.solutions.secrets().items() if k in only}
        for r in self.solutions.rows.values():
            r.state.set("대기" if r.login.key in only else "")
        self._running = self._shown
        self._save_secrets(cfg_path, self.solutions.secrets())
        self._stop.clear()
        self.stop_btn.configure(state="normal")
        self.start_btn.configure(state="disabled")
        self.progress.start(12)
        self.out.set("접속 중…\n")
        threading.Thread(target=self._worker, args=(cfg_path, secrets, self.outdir.get(), only), daemon=True).start()
        self.after(100, self._poll)

    def stop(self) -> None:
        self._stop.set()
        self.stop_btn.configure(state="disabled")
        self.app.status("중지하는 중… (열린 접속을 정리합니다)")

    def _worker(self, cfg_path: str, secrets: Secrets, outdir: str, only: set[str]) -> None:
        log = io.StringIO()
        run = None
        try:
            from ..collect.runner import collect
            from ..collect.transport import ParamikoTransport

            cfg = load_config(cfg_path)
            known = str(Path(cfg_path).resolve().parent / "known_hosts")
            password, pin = secrets.get(CM_LOGIN, ("", ""))
            transport = ParamikoTransport(cfg.host, cfg.username, password, cfg.port, cfg.shell_port,
                                          cfg.host_key, known, cfg.timeout, self._confirm_host_key, self._stop)

            def connect(d: Device) -> ParamikoTransport:
                return ParamikoTransport(d.host, d.username, secrets[d.login_key][0], d.sat_port or d.port, d.port,
                                         cfg.host_key, known, cfg.timeout, self._confirm_host_key, self._stop)

            standby = next((d.login_key for d in cfg.devices if d.type == STANDBY), None)
            res = collect(cfg, transport, outdir, log=lambda m: self._q.put(("log", m)), pin=pin,
                          connect=connect, only=only, progress=lambda k, state: self._q.put(("state", k, state)),
                          standby_pin=secrets.get(standby, ("", ""))[1])
            ok, bad = res.counts()
            head = "중지함 (받은 결과까지만 저장)" if res.stopped else "저장"
            log.write(f"{head}: {res.out_dir}  (성공 {ok} / 실패 {bad})\n")
            for line in res.failure_lines():
                log.write(f"  {line}\n")
            run = runs.load(res.out_dir)
        except Exception as e:
            log.write(f"수집 실패: {e}\n")
        self._q.put(("done", log.getvalue(), run))

    def _poll(self) -> None:
        try:
            while True:
                item = self._q.get_nowait()
                if item[0] == "ask":
                    _, msg, ev, ans = item
                    ans.append(messagebox.askyesno("호스트 키 확인", msg + "\n\n이 장비가 맞습니까?"))
                    ev.set()
                elif item[0] == "log":  # 진행 상황 (트렁크 그룹이 많으면 오래 걸림)
                    self.out.text.insert("end", item[1] + "\n")
                    self.out.text.see("end")
                elif item[0] == "state":
                    if self._shown == self._running and item[1] in self.solutions.rows:
                        self.solutions.rows[item[1]].state.set(item[2])
                elif item[0] == "done":
                    _, text, run = item
                    for r in self.solutions.rows.values():  # 차례가 오지 않은 솔루션
                        if r.state.get() in ("대기", "수집 중"):
                            r.state.set("수집 안 함")
                    self.progress.stop()
                    self.start_btn.configure(state="normal")
                    self.stop_btn.configure(state="disabled")
                    self.out.set(text)
                    if run is not None and run.stopped:
                        self.app.status("중지했습니다. 받은 결과는 폴더에 저장돼 있습니다.")
                    elif run is not None and run.files:
                        self.app.inspect.load_run(run)
                        self.app.show(self.app.inspect)
                    else:
                        self.app.status("수집하지 못했습니다. 위 실패 이유를 확인하세요.")
                    return
        except queue.Empty:
            pass
        self.after(100, self._poll)


# ---------------------------------------------------------------- 탭 4: VM 배포 스크립트

class VmPatchTab(ttk.Frame):
    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        self.file = FileList(self, "install_vm.py 를 끌어다 놓으세요", multiple=False, on_change=self.preview)
        self.file.pack(fill="x")
        opt = ttk.Frame(self)
        opt.pack(fill="x", pady=6)
        self.os_name = tk.StringVar(value="rocky")
        self.product = tk.StringVar(value="smgr")
        self.version = tk.StringVar(value="10.3")
        for label, var, values in (("호스트 OS", self.os_name, ["rocky", "rhel"]),
                                   ("제품", self.product, ["smgr", "cm", "aes", "sm"]),
                                   ("버전", self.version, ["10.1", "10.2", "10.3"])):
            ttk.Label(opt, text=label).pack(side="left")
            ttk.Combobox(opt, textvariable=var, values=values, width=8).pack(side="left", padx=(2, 12))
        ttk.Button(opt, text="미리보기", command=self.preview).pack(side="left")
        ttk.Button(opt, text="적용(백업 후 수정)", command=self.apply).pack(side="left", padx=6)
        self.out = OutputBox(self)
        self.out.pack(fill="both", expand=True)

    def _argv(self) -> list[str]:
        argv = [self.file.files[0]]
        for flag, var in (("--os", self.os_name), ("--product", self.product), ("--version", self.version)):
            if var.get().strip():
                argv += [flag, var.get().strip()]
        return argv

    def preview(self) -> None:
        if not self.file.files:
            return
        code, text = run_cli(vmpatch_cli.main, self._argv() + ["--dry-run"])
        self.out.set(text or "바꿀 부분이 없습니다.")
        self.app.status("미리보기: 파일은 바뀌지 않았습니다.")

    def apply(self) -> None:
        if not self.file.files:
            return
        if not messagebox.askyesno("VM 배포 스크립트", "미리보기 내용대로 파일을 수정합니다. (원본은 백업)\n진행할까요?"):
            return
        code, text = run_cli(vmpatch_cli.main, self._argv())
        self.out.set(text)
        self.app.status("수정 완료" if code == 0 else f"수정 실패 (종료코드 {code})")


class DeployCheckTab(ttk.Frame):
    """VM 배포 전 입력값 검사: install_vm.py 에 넣을 값 + 호스트 명령 출력(붙여 넣기)."""

    FIELDS = (("vm_name", "VM 이름"), ("ip", "VM IP"), ("prefix", "넷마스크(24 또는 255.255.255.0)"),
              ("gateway", "게이트웨이"), ("dns", "DNS (쉼표로 여러 개)"), ("host_ip", "KVM 호스트 IP"),
              ("peer_ip", "이중화 상대 IP (CM, 단독이면 비움)"), ("bridge", "브리지 (예: br0)"),
              ("disk_gb", "VM 디스크 합계(GB)"))

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=10)
        self.app = app
        top = ttk.Frame(self)
        top.pack(fill="x")
        form = ttk.Frame(top)
        form.pack(side="left", fill="y")
        self.product = tk.StringVar(value="cm")
        ttk.Label(form, text="제품").grid(row=0, column=0, sticky="w", pady=1)
        ttk.Combobox(form, textvariable=self.product, values=list(deploy.PRODUCTS), width=8,
                     state="readonly").grid(row=0, column=1, sticky="w", pady=1)
        self.vars: dict[str, tk.StringVar] = {}
        for r, (key, label) in enumerate(self.FIELDS, 1):
            ttk.Label(form, text=label).grid(row=r, column=0, sticky="w", pady=1)
            var = tk.StringVar(value="24" if key == "prefix" else "")
            ttk.Entry(form, textvariable=var, width=22).grid(row=r, column=1, sticky="w", pady=1)
            self.vars[key] = var
        host = ttk.Frame(top)
        host.pack(side="left", fill="both", expand=True, padx=(12, 0))
        ttk.Label(host, text=f"호스트에서 `df -h {deploy.IMAGE_DIR}` 결과 붙여 넣기 (선택)").pack(anchor="w")
        self.df_text = tk.Text(host, height=4, width=50, font=("Consolas", 9))
        self.df_text.pack(fill="x")
        ttk.Label(host, text="호스트에서 `ip -br addr` 결과 붙여 넣기 (선택)").pack(anchor="w", pady=(6, 0))
        self.ip_text = tk.Text(host, height=6, width=50, font=("Consolas", 9))
        self.ip_text.pack(fill="both", expand=True)
        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=6)
        ttk.Button(btns, text="검사", command=self.run).pack(side="left")
        self.summary = ttk.Label(btns, text="")
        self.summary.pack(side="left", padx=10)
        self.tree = ttk.Treeview(self, columns=("판정", "항목", "내용"), show="headings", height=8)
        for col, w in (("판정", 80), ("항목", 120), ("내용", 640)):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w, anchor="center" if col == "판정" else "w", stretch=col == "내용")
        self.tree.tag_configure("bad", foreground="#c62828")
        self.tree.tag_configure("warn", foreground="#b26a00")
        self.tree.tag_configure("good", foreground="#1a7f37")
        self.tree.pack(fill="both", expand=True)

    def plan(self) -> deploy.Plan:
        v = {k: var.get() for k, var in self.vars.items()}
        dns = [d for d in re.split(r"[,\s]+", v.pop("dns")) if d]
        return deploy.Plan(product=self.product.get(), dns=dns, **v)

    def run(self) -> list:
        host = deploy.host_info(self.df_text.get("1.0", "end"), self.ip_text.get("1.0", "end"))
        checks = deploy.check(self.plan(), host)
        self.tree.delete(*self.tree.get_children())
        order = {deploy.ERROR: 0, deploy.CHECK: 1, deploy.OK: 2}
        for c in sorted(checks, key=lambda c: order[c.level]):
            tag = {deploy.ERROR: "bad", deploy.CHECK: "warn"}.get(c.level, "good")
            self.tree.insert("", "end", values=(c.level, c.item, c.message), tags=(tag,))
        line = deploy.summary_line(checks)
        self.summary.configure(text=line)
        self.app.status(f"배포 전 검사: {line}")
        return checks


class VmDeployTab(ttk.Frame):
    """VM 배포 관련 기능을 한 탭에: install_vm.py 수정 + 배포 전 검사."""

    def __init__(self, master, app: "App"):
        super().__init__(master)
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True)
        self.check = DeployCheckTab(self.nb, app)
        self.patch = VmPatchTab(self.nb, app)
        self.nb.add(self.check, text=" 배포 전 검사 ")
        self.nb.add(self.patch, text=" install_vm.py 수정 ")


# ---------------------------------------------------------------- 창

def open_path(path: str) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(path)  # type: ignore[attr-defined]
    except OSError:
        pass


class App:
    def __init__(self) -> None:
        self.root = _make_root()
        self.root.title(f"PBX 점검 도구 {version_label()}")
        self.root.geometry("960x720")
        self.root.minsize(760, 560)
        style = ttk.Style(self.root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        self.templates = TemplateStore()  # 사이트별 점검 문서 양식 (%APPDATA%\\pbx-ops\\templates)
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=6, pady=6)
        self.inspect = InspectTab(self.nb, self)
        self.holiday = HolidayTab(self.nb, self)
        self.collect = CollectTab(self.nb, self)
        self.vmdeploy = VmDeployTab(self.nb, self)
        self.vmpatch = self.vmdeploy.patch
        for tab, name in ((self.collect, "자동 수집"), (self.inspect, "정기점검"),
                          (self.holiday, "holiday-table"), (self.vmdeploy, "VM 배포")):
            self.nb.add(tab, text=f"  {name}  ")
        self._status = ttk.Label(self.root, text="준비", anchor="w", relief="sunken", padding=(6, 2))
        self._status.pack(fill="x", side="bottom")

    def status(self, msg: str) -> None:
        self._status.configure(text=msg)

    def status_text(self) -> str:
        return str(self._status.cget("text"))

    def show(self, tab: ttk.Frame) -> None:
        self.nb.select(tab)

    def run(self) -> None:
        self.root.mainloop()


def main(argv: list[str] | None = None) -> int:
    App().run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
