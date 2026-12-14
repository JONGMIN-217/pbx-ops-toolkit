"""CM 백업 최근 날짜.

사내 방식 (사용자 확인 2026-12-11): 웹 Backup Now → Full Backup, sftp, 경로 /var/home/ftp/pub.
그 폴더에 xln_<호스트>_<HHMMSS>_<YYYYMMDD>.tar.gz 가 백업 결과로 쌓인다.
→ `ls -l /var/home/ftp/pub/` 출력에서 파일명의 날짜로 가장 최근 백업을 찾는다
  (ls 의 시각은 서버 시간대라 파일명 날짜와 하루 차이 날 수 있어 파일명 기준).

판정 (사용자 기준 2026-12-14, 점검 주기별):
  백업 파일이 없으면 확인필요.
  매월 점검 사이트는 마지막 백업 후 3개월, 분기 점검 사이트는 6개월이 지나면 확인필요.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

BACKUP_DIR = "/var/home/ftp/pub/"
LIST_COMMAND = f"ls -l {BACKUP_DIR}"
_FILE = re.compile(r"\b(xln|full|os|security)_([A-Za-z0-9\-]+)_(\d{6})_(\d{8})\.tar(?:\.gz)?\b")
_LS_LINE = re.compile(r"^[-d][rwx-]{9}")


# 점검 주기 → (화면 표시, 허용 개월 수)
CYCLES = {"monthly": ("매월", 3), "quarterly": ("분기", 6)}
DEFAULT_CYCLE = "monthly"
_CYCLE_ALIASES = {"매월": "monthly", "월": "monthly", "month": "monthly",
                  "분기": "quarterly", "quarter": "quarterly"}


def normalize_cycle(value: str | None) -> str:
    """설정·화면 값(monthly/quarterly/매월/분기)을 monthly|quarterly 로. 모르면 ValueError."""
    v = (value or DEFAULT_CYCLE).strip().lower()
    v = _CYCLE_ALIASES.get(v, v)
    if v not in CYCLES:
        raise ValueError(f"점검 주기는 {', '.join(CYCLES)} (매월/분기) 중 하나")
    return v


def add_months(d: date, months: int) -> date:
    """d 에서 months 개월 뒤 (말일 넘치면 그 달 말일)."""
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    raise ValueError(d)


@dataclass
class BackupFile:
    name: str
    kind: str
    when: datetime


def looks_like_listing(text: str) -> bool:
    """`ls -l` 출력이고 백업 파일 이름이 있으면 True (화면에서 파일 종류 판별용)."""
    lines = [l for l in text.splitlines() if l.strip()]
    return any(_LS_LINE.match(l) for l in lines) and bool(_FILE.search(text))


def parse_listing(text: str) -> list[BackupFile]:
    out = []
    for m in _FILE.finditer(text):
        try:
            when = datetime.strptime(m.group(4) + m.group(3), "%Y%m%d%H%M%S")
        except ValueError:
            continue
        out.append(BackupFile(m.group(0), m.group(1), when))
    return sorted(out, key=lambda b: b.when)


def item_summary(text: str, now: datetime, cycle: str = DEFAULT_CYCLE):
    """항목별 요약 한 줄 (cm_sat.summary.ItemSummary). cycle: 점검 주기(monthly|quarterly)."""
    from ..cm_sat.summary import CHECK, OK, ItemSummary

    files = parse_listing(text)
    if not files:
        return ItemSummary(LIST_COMMAND.strip(), "백업", CHECK, 0, 1, f"{BACKUP_DIR} 에 백업 파일(xln_*.tar.gz) 없음")
    last = files[-1]
    days = (now.date() - last.when.date()).days
    ago = "오늘" if days == 0 else f"{days}일 전"
    label, months = CYCLES[normalize_cycle(cycle)]
    base = f"최근 백업 {last.when:%Y-%m-%d} ({ago}), 백업 파일 {len(files)}개"
    if now.date() > add_months(last.when.date(), months):
        return ItemSummary(LIST_COMMAND.strip(), "백업", CHECK, len(files), 1,
                           f"{base} — {label} 점검 기준 {months}개월 지남, 백업 필요")
    return ItemSummary(LIST_COMMAND.strip(), "백업", OK, len(files), 0,
                       f"{base} ({label} 점검 기준 {months}개월 이내)")
