"""보고서 입력 승인 창 (사용자 12-22).

칸마다 넣을 값과 근거를 보여 주고, 작업자가 승인한 칸만 점검 문서에 넣는다.
값은 정해진 것만 고른다 (결과 OK/✓, 양식의 체크 항목, 계산한 값). 직접 입력 칸은 없다.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..report_fill import review
from ..report_fill.guard import TemplateChanged

EMPTY = "(비움)"
FILTERS = {"전체": None, "확인필요": review.CHECK, "자동": review.AUTO, "수동": review.MANUAL, "승인한 칸": "approved"}
COLS = ("승인", "구분", "시트", "칸", "항목", "넣을 값")
WIDTHS = (44, 90, 90, 50, 300, 280)


class ReviewDialog(tk.Toplevel):
    def __init__(self, master, template: str, props: list[review.Proposal], allowed: dict[str, set[str]],
                 default_out: str, on_done=None):
        super().__init__(master)
        self.title("보고서 입력 승인")
        self.geometry("1000x640")
        self.template, self.props, self.allowed = template, props, allowed
        self.default_out, self.on_done = default_out, on_done
        self.current: int | None = None

        top = ttk.Frame(self, padding=(10, 8))
        top.pack(fill="x")
        ttk.Label(top, text="보기").pack(side="left")
        self.filter = tk.StringVar(value="전체")
        fb = ttk.Combobox(top, textvariable=self.filter, values=list(FILTERS), width=10, state="readonly")
        fb.pack(side="left", padx=4)
        fb.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        self.summary = ttk.Label(top, text="")
        self.summary.pack(side="left", padx=12)

        body = ttk.Frame(self, padding=(10, 0))
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(body, columns=COLS, show="headings", selectmode="extended")
        for c, w in zip(COLS, WIDTHS):
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor="center" if c in ("승인", "구분", "칸") else "w",
                             stretch=c in ("항목", "넣을 값"))
        self.tree.tag_configure(review.CHECK, foreground="#c62828")
        self.tree.tag_configure(review.AUTO, foreground="#1a7f37")
        self.tree.tag_configure(review.MANUAL, foreground="#555")
        ys = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", self._selected)
        self.tree.bind("<Double-1>", lambda _e: self.toggle())

        side = ttk.Frame(self, padding=(10, 6))
        side.pack(fill="x")
        ttk.Label(side, text="근거 (프로그램이 읽은 내용)").grid(row=0, column=0, sticky="w")
        self.evidence = tk.Text(side, height=6, wrap="word")
        self.evidence.grid(row=1, column=0, rowspan=3, sticky="nsew")
        side.columnconfigure(0, weight=1)
        ttk.Label(side, text="넣을 값").grid(row=0, column=1, sticky="w", padx=(10, 0))
        self.value = tk.StringVar()
        self.value_box = ttk.Combobox(side, textvariable=self.value, width=34, state="readonly")
        self.value_box.grid(row=1, column=1, sticky="w", padx=(10, 0))
        self.value_box.bind("<<ComboboxSelected>>", lambda _e: self._value_changed())
        ttk.Button(side, text="선택한 칸 승인", command=lambda: self.set_approved(True)).grid(
            row=2, column=1, sticky="w", padx=(10, 0), pady=2)
        ttk.Button(side, text="선택한 칸 승인 취소", command=lambda: self.set_approved(False)).grid(
            row=3, column=1, sticky="w", padx=(10, 0))

        btns = ttk.Frame(self, padding=10)
        btns.pack(fill="x")
        ttk.Button(btns, text="정상 항목 모두 승인", command=self.approve_auto).pack(side="left")
        ttk.Label(btns, text="  (확인필요·수동 칸은 하나씩 확인해서 승인)", foreground="#666").pack(side="left")
        ttk.Button(btns, text="닫기", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="승인한 칸으로 보고서 만들기", command=self.save).pack(side="right", padx=6)
        self.refresh()

    # ---------------------------------------------------------------- 표
    def _visible(self) -> list[int]:
        f = FILTERS[self.filter.get()]
        if f is None:
            return list(range(len(self.props)))
        if f == "approved":
            return [i for i, p in enumerate(self.props) if p.approved]
        return [i for i, p in enumerate(self.props) if p.category == f]

    def _row(self, p: review.Proposal) -> tuple:
        kind = review.CATEGORY_KO[p.category] + ("(출력)" if p.has_output else "")
        return ("☑" if p.approved else "☐", kind, p.sheet, p.coord, p.label,
                p.choice if p.choice is not None else EMPTY)

    def refresh(self) -> None:
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for i in self._visible():
            p = self.props[i]
            self.tree.insert("", "end", iid=str(i), values=self._row(p), tags=(p.category,))
        keep = [s for s in sel if self.tree.exists(s)]
        if keep:
            self.tree.selection_set(keep)
        self._summary()

    def _summary(self) -> None:
        n = {k: sum(1 for p in self.props if p.category == k) for k in review.CATEGORY_KO}
        ok = sum(1 for p in self.props if p.write_value is not None)
        self.summary.configure(text=f"확인필요 {n[review.CHECK]} · 자동 {n[review.AUTO]} · 수동 {n[review.MANUAL]}"
                                    f"   /   넣을 칸(승인) {ok}")

    def _update_row(self, i: int) -> None:
        if self.tree.exists(str(i)):
            self.tree.item(str(i), values=self._row(self.props[i]))
        self._summary()

    def _selected(self, _e=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        i = int(sel[0])
        self.current = i
        p = self.props[i]
        self.evidence.delete("1.0", "end")
        self.evidence.insert("1.0", "\n".join(p.evidence) or "-")
        self.value_box.configure(values=[EMPTY] + p.choices)
        self.value.set(p.choice if p.choice is not None else EMPTY)

    def _value_changed(self) -> None:
        if self.current is None:
            return
        v = self.value.get()
        p = self.props[self.current]
        p.select(None if v == EMPTY else v)
        if p.choice is None:
            p.approved = False
        self._update_row(self.current)

    # ---------------------------------------------------------------- 승인
    def selected_indexes(self) -> list[int]:
        return [int(s) for s in self.tree.selection()]

    def set_approved(self, flag: bool) -> None:
        empty = []
        for i in self.selected_indexes():
            p = self.props[i]
            if flag and p.choice is None:
                empty.append(f"{p.sheet}!{p.coord}")
                continue
            p.approved = flag
            self._update_row(i)
        if empty:
            messagebox.showinfo("승인", "넣을 값을 먼저 고르세요: " + ", ".join(empty[:5]), parent=self)

    def toggle(self) -> None:
        sel = self.selected_indexes()
        if sel:
            self.set_approved(not self.props[sel[0]].approved)

    def approve_auto(self) -> None:
        n = review.approve_auto(self.props)
        self.refresh()
        messagebox.showinfo("승인", f"정상 항목 {n}칸을 승인했습니다.", parent=self)

    def save(self) -> None:
        if not any(p.write_value is not None for p in self.props):
            messagebox.showinfo("보고서", "승인한 칸이 없습니다.", parent=self)
            return
        out = filedialog.asksaveasfilename(parent=self, initialfile=self.default_out, defaultextension=".xlsx",
                                           filetypes=[("엑셀", "*.xlsx")])
        if not out:
            return
        try:
            n = review.write(self.template, out, self.props, self.allowed)
        except (TemplateChanged, OSError, ValueError) as e:
            messagebox.showerror("보고서", f"보고서를 만들지 못했습니다: {e}", parent=self)
            return
        if self.on_done:
            self.on_done(out, n)
