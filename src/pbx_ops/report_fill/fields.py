"""점검 문서 양식의 '입력 가능한 칸' 목록.

등록한 양식은 절대 고치지 않고, 이 목록에 있는 칸에만 정해진 결과를 넣는다 (사용자 12-22).

  점검내역 시트 : 항목 행(구분 열이 A/U)의 Status 칸, Remark 칸, '점검 일자' 머리글 아래 칸
  표지 시트     : '확인일자' 줄에서 이미 날짜(숫자)가 있는 칸
  CTI·녹취 시트 : 항목 행의 Master/Slave 칸 (디스크처럼 아래로 이어진 칸 포함)

칸 종류(kind)
  status : 비어 있는 결과 칸 → OK / ✓ 중 하나
  value  : 양식에 틀 글자가 있는 칸(' IDLE  :   %', ' U (   ) A (   )') → 출력에서 계산한 값
  check  : Wingdings 체크박스(¨)가 있는 칸 → 체크만
  remark : Remark 칸
  date   : 날짜 칸
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass

from .xlsx import read_cells, read_raw_cells, sheet_paths

MAIN_SHEET = "점검내역"
COVER_SHEET = "표지"
STATUS_CHOICES = ("OK", "✓")
_ITEM_MARK = re.compile(r"^[AU]$")


@dataclass(frozen=True)
class Field:
    sheet: str
    coord: str
    kind: str  # status | value | check | remark | date
    label: str  # 화면에 보일 항목 이름 (Item/Description)
    template_text: str = ""  # 양식에 원래 있던 글자 (틀)

    @property
    def choices(self) -> tuple[str, ...]:
        return STATUS_CHOICES if self.kind == "status" else ()


def _rc(coord: str) -> tuple[str, int]:
    m = re.match(r"([A-Z]+)(\d+)$", coord)
    return m.group(1), int(m.group(2))


def _kind(text: str) -> str:
    if "¨" in text:
        return "check"
    return "value" if text.strip() else "status"


def _header(cells: dict[str, str], word: str) -> tuple[str, int] | None:
    hits = sorted((_rc(c)[1], _rc(c)[0]) for c, v in cells.items() if v.strip().lower() == word.lower())
    return (hits[0][1], hits[0][0]) if hits else None


def _item_rows(cells: dict[str, str], after: int, mark_col: str = "C") -> list[int]:
    end = min((r for c, v in cells.items() for col, r in [_rc(c)]
               if col == mark_col and r > after and v.strip().startswith("Recommendation")), default=10 ** 6)
    return sorted(r for c, v in cells.items() for col, r in [_rc(c)]
                  if col == mark_col and after < r < end and _ITEM_MARK.match(v.strip()))


def _label(cells: dict[str, str], row: int) -> str:
    item, desc = cells.get(f"D{row}", "").strip(), cells.get(f"E{row}", "").strip()
    return f"{item} / {desc}" if desc and desc != item else item


def _main_fields(name: str, cells: dict[str, str]) -> list[Field]:
    out: list[Field] = []
    for c, v in cells.items():
        if v.strip() == "점검 일자":
            col, row = _rc(c)
            out.append(Field(name, f"{col}{row + 1}", "date", "점검 일자", cells.get(f"{col}{row + 1}", "")))
    head = _header(cells, "Status")
    remark = _header(cells, "Remark")
    if head is None:
        return out
    scol, hrow = head
    for r in _item_rows(cells, hrow):
        text = cells.get(f"{scol}{r}", "")
        out.append(Field(name, f"{scol}{r}", _kind(text), _label(cells, r), text))
        if remark:
            out.append(Field(name, f"{remark[0]}{r}", "remark", _label(cells, r), cells.get(f"{remark[0]}{r}", "")))
    return out


def _cover_fields(name: str, cells: dict[str, str], raw: dict) -> list[Field]:
    out = []
    for c, v in cells.items():
        if v.replace(" ", "") != "확인일자":
            continue
        _, row = _rc(c)
        for rc, (t, val) in raw.items():
            if _rc(rc)[1] == row and rc != c and t in (None, "n") and re.fullmatch(r"\d+(\.\d+)?", val or ""):
                out.append(Field(name, rc, "date", "표지 확인일자", val))
    return out


def _server_fields(name: str, cells: dict[str, str]) -> list[Field]:
    """CTI·녹취 시트: 'Master'(·'Slave') 머리글 열의 항목 행 칸."""
    out: list[Field] = []
    heads = sorted(_rc(c)[::-1] for c, v in cells.items() if v.strip().lower() == "master")
    if not heads:
        return out
    hrow = heads[0][0]
    cols = [_rc(c)[0] for c, v in cells.items() if v.strip().lower() in ("master", "slave") and _rc(c)[1] == hrow]
    rows = _item_rows(cells, hrow)
    seen = set()
    for r in rows:
        for col in cols:
            run = [r]
            nxt = r + 1
            while (nxt not in rows and not cells.get(f"C{nxt}", "").strip()
                   and ("% (" in cells.get(f"{col}{nxt}", "") or "¨" in cells.get(f"{col}{nxt}", ""))):
                run.append(nxt)
                nxt += 1
            for rr in run:
                coord = f"{col}{rr}"
                if coord in seen:
                    continue
                seen.add(coord)
                text = cells.get(coord, "")
                label = _label(cells, r) + (f" ({cells.get(f'{col}{hrow}', '').strip()})" if len(cols) > 1 else "")
                out.append(Field(name, coord, _kind(text), label, text))
    return out


def scan(template: str) -> list[Field]:
    """양식 파일에서 입력 가능한 칸 목록."""
    out: list[Field] = []
    with zipfile.ZipFile(template) as z:
        paths = sheet_paths(z)
        for name, path in paths.items():
            cells = read_cells(z, path)
            if name == MAIN_SHEET:
                out += _main_fields(name, cells)
            elif name == COVER_SHEET:
                out += _cover_fields(name, cells, read_raw_cells(z, path))
            elif any(v.strip().lower() == "master" for v in cells.values()):
                out += _server_fields(name, cells)
    return out


def allowed(fields: list[Field]) -> dict[str, set[str]]:
    """시트 이름 → 입력 가능한 칸 주소."""
    out: dict[str, set[str]] = {}
    for f in fields:
        out.setdefault(f.sheet, set()).add(f.coord)
    return out
