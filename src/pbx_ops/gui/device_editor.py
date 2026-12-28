"""사이트 설정 창의 'CM 외 장비' 목록 (추가·수정·삭제)."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..collect.devices import PROFILES, Device

_LABELS = {p.label: key for key, p in PROFILES.items()}


class DeviceEditor(ttk.Frame):
    COLUMNS = (("종류", 80), ("이름", 100), ("주소", 120), ("계정", 90), ("포트", 50))

    def __init__(self, master, devices: list[Device]):
        super().__init__(master)
        self.devices = list(devices)
        self.tree = ttk.Treeview(self, columns=[c for c, _ in self.COLUMNS], show="headings", height=4,
                                 selectmode="browse")
        for c, w in self.COLUMNS:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._pick)
        row = ttk.Frame(self)
        row.pack(fill="x", pady=(2, 0))
        self.type = tk.StringVar(value=next(iter(_LABELS)))
        self.vars = {k: tk.StringVar() for k in ("name", "host", "username", "port")}
        self.vars["port"].set("22")
        ttk.Combobox(row, textvariable=self.type, values=list(_LABELS), width=9, state="readonly").pack(side="left")
        for key, label, width in (("name", "이름", 9), ("host", "주소", 14), ("username", "계정", 9), ("port", "포트", 4)):
            ttk.Label(row, text=f" {label}").pack(side="left")
            ttk.Entry(row, textvariable=self.vars[key], width=width).pack(side="left")
        ttk.Button(row, text="넣기", width=5, command=self.put).pack(side="left", padx=(6, 2))
        ttk.Button(row, text="빼기", width=5, command=self.remove).pack(side="left")
        self.note = ttk.Label(self, text="", foreground="#c62828")
        self.note.pack(anchor="w")
        self._show()

    def _show(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for i, d in enumerate(self.devices):
            self.tree.insert("", "end", iid=str(i), values=(d.profile.label, d.name, d.host, d.username, d.port))

    def _pick(self, _event=None) -> None:
        sel = self.tree.selection()
        if sel:
            d = self.devices[int(sel[0])]
            self.type.set(d.profile.label)
            for key, var in self.vars.items():
                var.set(str(getattr(d, key)))

    def put(self) -> bool:
        """입력 줄을 목록에 넣는다. 같은 이름이 있으면 그 장비를 고친다."""
        v = {k: var.get().strip() for k, var in self.vars.items()}
        if not (v["name"] and v["host"] and v["username"]):
            self.note.configure(text="장비 이름, 주소, 계정을 모두 입력하세요")
            return False
        if not v["port"].isdigit():
            self.note.configure(text="장비 포트는 숫자로 입력하세요")
            return False
        d = Device(v["name"], _LABELS[self.type.get()], v["host"], v["username"], int(v["port"]))
        at = next((i for i, o in enumerate(self.devices) if o.name.lower() == d.name.lower()), None)
        if at is None:
            self.devices.append(d)
        else:
            self.devices[at] = d
        self._clear()
        return True

    def remove(self) -> None:
        sel = self.tree.selection()
        if sel:
            del self.devices[int(sel[0])]
            self._clear()

    def _clear(self) -> None:
        self.note.configure(text="")
        self._show()
        self.vars["name"].set("")
        self.vars["host"].set("")

    def finish(self) -> bool:
        """저장 직전: 입력 줄에 적고 [넣기]를 안 누른 장비도 넣는다."""
        if not self.vars["name"].get().strip() and not self.vars["host"].get().strip():
            return True
        return self.put()
