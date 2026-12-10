"""공휴일 목록 → CM holiday-table 항목(기간) 변환.

규칙
- 연속된 공휴일은 한 기간으로 묶는다.
- 공휴일 사이에 주말(토·일)만 끼어 있으면 그 주말까지 포함해 한 기간으로 묶는다
  (예: 토 노동절 + 월 대체공휴일 → 토~월 1줄). 주말은 원래 휴무라 포함해도 라우팅이 같다는 전제.
- 연말~연초에 걸치는 기간은 12/31 과 1/1 에서 나눈다 (holiday-table 에 연도 칸이 없음).
- 각 기간은 시작 00:00 ~ 종료 23:59.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

# 흔한 공휴일 이름 → SAT 입력용 영문 약칭 (SAT 설명 칸은 영문/숫자 입력이 안전)
KO_EN = {
    "신정": "New Year",
    "새해": "New Year",
    "설날": "Seollal",
    "설": "Seollal",
    "삼일절": "Samiljeol",
    "3·1절": "Samiljeol",
    "3.1절": "Samiljeol",
    "노동절": "Labor Day",
    "근로자의날": "Labor Day",
    "어린이날": "Children Day",
    "부처님오신날": "Buddha Bday",
    "석가탄신일": "Buddha Bday",
    "현충일": "Memorial Day",
    "제헌절": "Constitution",
    "광복절": "Liberation",
    "추석": "Chuseok",
    "개천절": "Foundation",
    "한글날": "Hangul Day",
    "성탄절": "Christmas",
    "기독탄신일": "Christmas",
    "선거일": "Election",
    "임시공휴일": "Temp Holiday",
}
_SUB_RE = re.compile(r"^대체(?:공휴일)?\s*\(?\s*(.*?)\s*\)?$")
_DATE_RE = r"(\d{4})[-./]?(\d{1,2})[-./]?(\d{1,2})"
_LINE_RE = re.compile(r"^\s*" + _DATE_RE + r"(?:\s*~\s*" + _DATE_RE + r")?\s*[,\t ]?\s*(.*)$")


@dataclass(frozen=True)
class Holiday:
    day: date
    name: str = ""


@dataclass
class HolidayRange:
    start: date
    end: date
    names: list[str] = field(default_factory=list)  # 원래 이름(중복 제거, 순서 유지)

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


class InputError(ValueError):
    pass


def to_ascii_name(name: str) -> str:
    """SAT 설명 칸용 영문 이름. 대체공휴일은 원 공휴일 이름 + ' Sub'."""
    n = name.strip()
    if not n:
        return ""
    if n.isascii():
        return n
    m = _SUB_RE.match(n)
    if m:
        base = to_ascii_name(m.group(1)) if m.group(1) else ""
        return f"{base} Sub".strip() if base else "Substitute"
    key = n.replace(" ", "")
    return KO_EN.get(key, "Holiday")


def parse_holidays(text: str) -> list[Holiday]:
    """한 줄에 하나: `날짜 [~ 끝날짜] 이름`. '#' 주석, 빈 줄 무시. CSV(날짜,이름)도 허용."""
    out: list[Holiday] = []
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip().lstrip("﻿")
        if not line or line.startswith("#"):
            continue
        m = _LINE_RE.match(line)
        if not m:
            raise InputError(f"{no}번째 줄 날짜 형식 오류: {raw!r}")
        try:
            d1 = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            d2 = date(int(m.group(4)), int(m.group(5)), int(m.group(6))) if m.group(4) else d1
        except ValueError as e:
            raise InputError(f"{no}번째 줄 없는 날짜: {raw!r} ({e})") from None
        if d2 < d1:
            raise InputError(f"{no}번째 줄 끝날짜가 시작보다 빠름: {raw!r}")
        name = m.group(7).strip().strip(",").strip()
        d = d1
        while d <= d2:
            out.append(Holiday(d, name))
            d += timedelta(days=1)
    return out


def _is_weekend(d: date) -> bool:
    return d.weekday() >= 5


def build_ranges(
    holidays: list[Holiday],
    bridge_weekends: bool = True,
    drop_weekend_only: bool = False,
) -> list[HolidayRange]:
    """공휴일 목록을 holiday-table 기간 목록으로 만든다.

    drop_weekend_only: 묶은 뒤에도 주말만으로 된 기간(예: 일요일 현충일)은 뺀다.
    """
    by_day: dict[date, list[str]] = {}
    for h in holidays:
        names = by_day.setdefault(h.day, [])
        if h.name and h.name not in names:
            names.append(h.name)
    days = sorted(by_day)
    ranges: list[HolidayRange] = []
    for d in days:
        if ranges:
            cur = ranges[-1]
            gap = [cur.end + timedelta(days=i) for i in range(1, (d - cur.end).days)]
            same_year = d.year == cur.end.year
            joinable = (d - cur.end).days == 1 or (bridge_weekends and gap and all(_is_weekend(g) for g in gap))
            if joinable and same_year:
                cur.end = d
                for n in by_day[d]:
                    if n not in cur.names:
                        cur.names.append(n)
                continue
        ranges.append(HolidayRange(d, d, list(by_day[d])))

    if drop_weekend_only:
        ranges = [r for r in ranges if not all(_is_weekend(r.start + timedelta(days=i)) for i in range(r.days))]
    return ranges


def describe(r: HolidayRange, max_len: int) -> str:
    """기간 설명(영문). 대체공휴일은 원 공휴일과 같이 묶이면 생략."""
    parts: list[str] = []
    for n in r.names:
        en = to_ascii_name(n)
        base = en[:-4] if en.endswith(" Sub") else en
        if en.endswith(" Sub") and base in parts:
            continue
        if en and en not in parts:
            parts.append(en)
    text = "/".join(parts) or "Holiday"
    return text[:max_len].rstrip()


# ---------------------------------------------------------------- 현재 테이블 읽기·비교
_ENTRY_RE = re.compile(
    r"^\s*(\d{1,2})\s+(\d{1,2})\s+(\d{1,2})\s+(\d{1,2})\s+(\d{1,2})\s+(\d{1,2})\s+(\d{1,2})\s+(\d{1,2})\s*(.*?)\s*$"
)
_TABLE_HDR_RE = re.compile(r"Number:\s*(\d+)\s+Name:\s*(.*?)\s*$")


@dataclass
class TableEntry:
    start: tuple[int, int]  # (월, 일)
    end: tuple[int, int]
    description: str = ""
    slot: int = 0  # 화면상 줄 번호(1~15). 빈 줄도 센다. 0 = 모름


def parse_table(text: str) -> tuple[str, str, list[TableEntry]]:
    """`display holiday-table N` 출력 → (번호, 이름, 항목 목록). 빈 줄(빈 칸 항목)은 무시.

    화면 캡처(export screen capture)와 export fields 형식 모두 받는다.
    """
    from ..cm_sat.formats import detect_format, parse_fields

    if detect_format(text) == "fields":
        pr = parse_fields(text, forced_command="display holiday-table")
        if pr and pr.records:
            t = pr.records[0]
            return t["number"], t["name"], [
                TableEntry(e["start"], e["end"], e["description"], e.get("slot", 0)) for e in t["entries"]
            ]
    number, name, entries = "", "", []
    slot = 0  # 열 머리("Month Day ...") 다음 줄부터 1번 줄
    for line in text.replace("\r\n", "\n").split("\n"):
        if slot:
            slot += 1
        if "Month Day" in line:
            slot = 1
        if line.lstrip().startswith("#"):
            continue
        h = _TABLE_HDR_RE.search(line)
        if h:
            number, name = h.group(1), h.group(2)
            continue
        m = _ENTRY_RE.match(line)
        if m:
            v = [int(m.group(i)) for i in range(1, 9)]
            entries.append(TableEntry((v[0], v[1]), (v[4], v[5]), m.group(9), slot - 1 if slot else 0))
    return number, name, entries


def covered_days(entries: list[TableEntry], year: int) -> set[date]:
    """테이블 항목이 덮는 날짜 (연도는 비교 대상 연도로 가정)."""
    days: set[date] = set()
    for e in entries:
        try:
            d, end = date(year, *e.start), date(year, *e.end)
        except ValueError:
            continue
        while d <= end:
            days.add(d)
            d += timedelta(days=1)
    return days


def compare(entries: list[TableEntry], holidays: list[Holiday]) -> tuple[list[Holiday], list[date]]:
    """(빠진 공휴일, 공휴일이 아닌 평일인데 테이블에 있는 날)."""
    if not holidays:
        return [], []
    year = holidays[0].day.year
    cov = covered_days(entries, year)
    hdays = {h.day for h in holidays}
    seen: set[date] = set()
    missing = []
    for h in sorted(holidays, key=lambda x: x.day):
        if h.day not in cov and h.day not in seen:
            missing.append(h)
            seen.add(h.day)
    extra = sorted(d for d in cov if d not in hdays and not _is_weekend(d))
    return missing, extra


# ---------------------------------------------------------------- 줄별 변경 계획
@dataclass
class SlotChange:
    slot: int
    old: TableEntry | None
    new: HolidayRange | None
    new_desc: str = ""

    @property
    def action(self) -> str:
        if self.new is None:
            return "지우기" if self.old else ""
        if self.old is None:
            return "추가"
        same = self.old.start == (self.new.start.month, self.new.start.day) and \
            self.old.end == (self.new.end.month, self.new.end.day) and self.old.description.strip() == self.new_desc
        return "그대로" if same else "변경"


def plan_slots(entries: list[TableEntry], rows: list[tuple[HolidayRange, str]], max_slots: int = 15) -> list[SlotChange]:
    """현재 테이블 → 새 테이블을 `change holiday-table` 화면 줄 단위로 맞춘다.

    같은 기간은 원래 줄에 둬서 입력할 줄을 줄이고, 나머지 새 기간은 바뀔 줄(옛 항목 → 빈 줄 순)에 날짜 순으로 넣는다.
    남는 옛 항목은 지우기. 줄 번호를 모르는 입력(slot 0)은 위에서부터 차례로 번호를 매긴다.
    """
    old_by_slot: dict[int, TableEntry] = {}
    nxt = 1
    for e in entries:
        s = e.slot
        if not s or s in old_by_slot:
            while nxt in old_by_slot:
                nxt += 1
            s = nxt
        old_by_slot[s] = e
    n_slots = max([max_slots, len(rows), *old_by_slot])
    plan = {s: SlotChange(s, old_by_slot.get(s), None) for s in range(1, n_slots + 1)}

    def key(r: HolidayRange):
        return (r.start.month, r.start.day), (r.end.month, r.end.day)

    pending = []
    for r, desc in rows:
        hit = next((p for p in plan.values() if p.new is None and p.old and (p.old.start, p.old.end) == key(r)), None)
        if hit:
            hit.new, hit.new_desc = r, desc
        else:
            pending.append((r, desc))
    # 같은 공휴일을 고친 것(기간이 겹침, 예: 08/15 → 08/15~08/16)은 그 줄에서 고친다
    rest = []
    for r, desc in pending:
        ns, ne = key(r)
        hit = next((p for p in plan.values() if p.new is None and p.old and p.old.start <= ne and ns <= p.old.end), None)
        if hit:
            hit.new, hit.new_desc = r, desc
        else:
            rest.append((r, desc))
    free = [p for p in plan.values() if p.new is None and p.old] + [p for p in plan.values() if p.old is None]
    for (r, desc), p in zip(rest, free):
        p.new, p.new_desc = r, desc
    return [plan[s] for s in sorted(plan)]
