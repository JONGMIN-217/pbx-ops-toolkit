"""솔루션별 접속 표. 솔루션마다 주소·계정·비밀번호가 한 줄이다.

SolutionEditor: 사이트 설정 창 (추가·수정·빼기)
SolutionRuns:   자동 수집 탭 (수집할 솔루션 선택, 비밀번호, 진행 상태)

비밀번호는 설정 파일(SiteForm)에 넣지 않고 Secrets 로 따로 주고받는다 (저장은 collect/vault.py).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..collect.devices import CM_LOGIN, GATEWAY_LOGIN, PROFILES, STANDBY, Device, Login
from ..collect.sites import SiteForm, missing_defaults
from ..collect.vault import Secrets

_CM, _AUTO = "cm", "auto"
_GRAY = "#666"
HIDDEN = "●"
SHOW_MS = 10_000  # 보기를 누른 뒤 다시 가릴 때까지


class RevealButton(ttk.Button):
    """비밀번호·PIN 칸을 잠깐 보여 준다. 다시 누르거나 10초가 지나면 가린다."""

    def __init__(self, master):
        super().__init__(master, text="비밀번호 보기", command=self.toggle)
        self.entries: list[ttk.Entry] = []
        self._timer: str | None = None

    @property
    def shown(self) -> bool:
        return self._timer is not None

    def toggle(self) -> None:
        if self.shown:
            self.hide()
            return
        self._apply("", "비밀번호 가리기")
        self._timer = self.after(SHOW_MS, self.hide)

    def hide(self) -> None:
        if self._timer is not None:
            self.after_cancel(self._timer)
            self._timer = None
        self._apply(HIDDEN, "비밀번호 보기")

    def _apply(self, show: str, text: str) -> None:
        self.entries = [e for e in self.entries if e.winfo_exists()]  # 뺀 줄 제외
        for e in self.entries:
            e.configure(show=show)
        self.configure(text=text)

    def add(self, entry: ttk.Entry) -> None:
        entry.configure(show="" if self.shown else HIDDEN)
        self.entries.append(entry)

    def destroy(self) -> None:
        if self._timer is not None:
            self.after_cancel(self._timer)
            self._timer = None
        super().destroy()


def _headings(frame: ttk.Frame, names: tuple[str, ...]) -> None:
    for c, name in enumerate(names):
        ttk.Label(frame, text=name, foreground=_GRAY).grid(row=0, column=c, sticky="w", padx=2)


class CommandTabs(ttk.Notebook):
    """솔루션마다 실행하는 명령. CM 만 고칠 수 있고 나머지는 정해져 있다 (collect/devices.py)."""

    def __init__(self, master, sat: list[str], shell: list[str]):
        super().__init__(master)
        cm = ttk.Frame(self, padding=6)
        self.add(cm, text="CM (Active)")
        self.sat = self._editor(cm, 0, "SAT 명령 (한 줄에 하나)", sat)
        self.shell = self._editor(cm, 1, "셸 명령 (한 줄에 하나)", shell)
        cm.rowconfigure(1, weight=1)
        ttk.Button(cm, text="빠진 기본 명령 추가", command=self.add_defaults).grid(row=2, column=0, sticky="w", padx=4, pady=(4, 0))
        for profile in PROFILES.values():
            page = ttk.Frame(self, padding=6)
            self.add(page, text=profile.label)
            note = "정해진 조회 명령 (바꿀 수 없음)"
            if profile is PROFILES[STANDBY]:
                note += " · SAT 명령은 Active 에서만 실행"
            ttk.Label(page, text=note, foreground=_GRAY).pack(anchor="w")
            ttk.Label(page, text="\n".join(profile.commands), justify="left").pack(anchor="w", pady=(4, 0))

    def add_defaults(self) -> None:
        """예전에 만든 사이트에 새로 생긴 기본 SAT 명령만 끝에 붙인다."""
        lines = [ln.strip() for ln in self.sat.get("1.0", "end").splitlines() if ln.strip()]
        lines += missing_defaults(lines)
        self.sat.delete("1.0", "end")
        self.sat.insert("1.0", "\n".join(lines))
        self.sat.see("end")

    @staticmethod
    def _editor(master, column: int, title: str, lines: list[str]) -> tk.Text:
        ttk.Label(master, text=title).grid(row=0, column=column, sticky="w", padx=4)
        text = tk.Text(master, height=11, width=40)
        text.insert("1.0", "\n".join(lines))
        text.grid(row=1, column=column, sticky="nsew", padx=4)
        master.columnconfigure(column, weight=1)
        return text


class EditRow:
    KEYS = (("name", 11), ("host", 15), ("port", 6), ("username", 12), ("password", 14), ("pin", 9))

    def __init__(self, kind: str, values: dict[str, str]):
        self.kind = kind  # _CM | _AUTO | PROFILES 의 키
        self.vars = {k: tk.StringVar(value=values.get(k, "")) for k, _ in self.KEYS}
        self.widgets: list[tk.Widget] = []

    @property
    def label(self) -> str:
        return {_CM: "CM", _AUTO: "G450 자동 찾기"}.get(self.kind) or PROFILES[self.kind].label

    @property
    def fixed(self) -> dict[str, str]:
        """입력 칸 대신 글자로 보여 줄 칸."""
        if self.kind == _CM:
            return {"name": ""}
        if self.kind == STANDBY:
            return {}
        return {"name": "", "host": "CM 에서 찾음", "pin": ""} if self.kind == _AUTO else {"pin": ""}

    def get(self, key: str) -> str:
        return self.vars[key].get().strip()

    @property
    def login_key(self) -> str:
        return {_CM: CM_LOGIN, _AUTO: GATEWAY_LOGIN}.get(self.kind, self.get("name"))


class SolutionEditor(ttk.Frame):
    def __init__(self, master, form: SiteForm, secrets: Secrets | None = None):
        super().__init__(master)
        self.table = ttk.Frame(self)
        self.table.pack(anchor="w")
        _headings(self.table, ("솔루션", "이름", "주소(IP)", "포트", "계정", "비밀번호", "SAT PIN"))
        self.rows: list[EditRow] = []
        add = ttk.Frame(self)
        add.pack(anchor="w", pady=(4, 0))
        self.reveal = RevealButton(add)
        secrets = secrets or {}

        def put(kind: str, key: str, **values: str) -> None:
            password, pin = secrets.get(key, ("", ""))
            self._insert(EditRow(kind, {**values, "password": password, "pin": pin}))

        put(_CM, CM_LOGIN, host=form.host, port=form.port, username=form.username)
        if form.gateway_user:
            put(_AUTO, GATEWAY_LOGIN, port=form.gateway_port, username=form.gateway_user)
        for d in form.devices:
            put(d.type, d.name, name=d.name, host=d.host, port=str(d.port), username=d.username)

        ttk.Label(add, text="솔루션 추가:").pack(side="left")
        for kind, label in [(_AUTO, "G450 자동 찾기")] + [(k, p.label) for k, p in PROFILES.items()]:
            ttk.Button(add, text=label, width=len(label) + 3,
                       command=lambda k=kind: self.add(k)).pack(side="left", padx=2)
        self.reveal.pack(side="left", padx=(16, 2))

    @property
    def cm(self) -> EditRow:
        return self.rows[0]

    def add(self, kind: str) -> EditRow:
        """빈 줄을 넣는다. G450 자동 찾기와 CM Standby 는 한 줄만."""
        same = next((r for r in self.rows if r.kind == kind), None)
        if kind in (_AUTO, STANDBY) and same:
            return same
        used = {r.get("name").lower() for r in self.rows}
        n = 1
        while f"{kind}{n}" in used:
            n += 1
        name = {_AUTO: "", STANDBY: STANDBY}.get(kind, f"{kind}{n}")
        row = EditRow(kind, {"name": name, "port": "22"})
        self._insert(row)
        return row

    def _insert(self, row: EditRow) -> None:
        self.rows.append(row)
        r = self.table.grid_size()[1]
        label = ttk.Label(self.table, text=row.label)
        label.grid(row=r, column=0, sticky="w", padx=2)
        row.widgets.append(label)
        for c, (key, width) in enumerate(EditRow.KEYS, 1):
            if key in row.fixed:
                w = ttk.Label(self.table, text=row.fixed[key], foreground=_GRAY)
            else:
                w = ttk.Entry(self.table, textvariable=row.vars[key], width=width)
                if key in ("password", "pin"):
                    self.reveal.add(w)
            w.grid(row=r, column=c, sticky="w", padx=2, pady=1)
            row.widgets.append(w)
        if row.kind != _CM:
            b = ttk.Button(self.table, text="빼기", width=5, command=lambda: self.remove(row))
            b.grid(row=r, column=len(EditRow.KEYS) + 1, padx=2)
            row.widgets.append(b)

    def remove(self, row: EditRow) -> None:
        self.rows.remove(row)
        for w in row.widgets:
            w.destroy()

    def problem(self) -> str:
        """저장하면 안 되는 이유 (없으면 빈칸). 나머지 검사는 sites.validate 가 한다."""
        for r in self.rows:
            if r.kind == _AUTO and not r.get("username"):
                return "G450 자동 찾기의 계정을 입력하세요 (안 쓰면 [빼기])"
            if r.kind != _CM and not r.get("port").isdigit():
                return f"{r.label} {r.get('name')} 의 포트는 숫자로 입력하세요"
        return ""

    def fill(self, form: SiteForm) -> None:
        """접속 정보를 form 에 넣는다 (비밀번호·PIN 제외)."""
        form.host, form.port, form.username = (self.cm.get(k) for k in ("host", "port", "username"))
        auto = next((r for r in self.rows if r.kind == _AUTO), None)
        if auto:
            form.gateway_user, form.gateway_port = auto.get("username"), auto.get("port")
        form.devices = [Device(r.get("name"), r.kind, r.get("host"), r.get("username"), int(r.get("port")))
                        for r in self.rows if r.kind in PROFILES]

    def secrets(self) -> Secrets:
        return {r.login_key: (r.vars["password"].get(), r.vars["pin"].get()) for r in self.rows}


class RunRow:
    def __init__(self, login: Login, password: str, pin: str):
        self.login = login
        self.on = tk.BooleanVar(value=True)
        self.password = tk.StringVar(value=password)
        self.pin = tk.StringVar(value=pin)
        self.state = tk.StringVar()


class SolutionRuns(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.rows: dict[str, RunRow] = {}
        self.reveal: RevealButton | None = None

    def show(self, logins: list[Login], secrets: Secrets) -> None:
        for w in self.winfo_children():
            w.destroy()
        self.rows = {n.key: RunRow(n, *secrets.get(n.key, ("", ""))) for n in logins}
        self.reveal = None
        if not logins:
            self.configure(height=1)
            return
        _headings(self, ("수집", "솔루션", "주소", "계정", "비밀번호", "SAT PIN", "상태"))
        self.reveal = RevealButton(self)
        self.reveal.grid(row=len(self.rows) + 1, column=4, sticky="w", padx=2, pady=(2, 0))
        for r, row in enumerate(self.rows.values(), 1):
            ttk.Checkbutton(self, variable=row.on).grid(row=r, column=0)
            for c, text in enumerate((row.login.label, row.login.host, row.login.username), 1):
                ttk.Label(self, text=text).grid(row=r, column=c, sticky="w", padx=(2, 12))
            password = ttk.Entry(self, textvariable=row.password, width=18)
            password.grid(row=r, column=4, padx=2, pady=1)
            self.reveal.add(password)
            if row.login.pin:
                pin = ttk.Entry(self, textvariable=row.pin, width=10)
                pin.grid(row=r, column=5, padx=2)
                self.reveal.add(pin)
            ttk.Label(self, textvariable=row.state).grid(row=r, column=6, sticky="w", padx=(8, 2))

    def secrets(self) -> Secrets:
        return {k: (r.password.get(), r.pin.get()) for k, r in self.rows.items()}

    def selected(self) -> list[RunRow]:
        return [r for r in self.rows.values() if r.on.get()]
