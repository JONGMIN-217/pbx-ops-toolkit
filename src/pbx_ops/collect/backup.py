"""CM 백업 최근 날짜.

사내 방식 (사용자 확인 2026-12-11): 웹 Backup Now → Full Backup, sftp, 경로 /var/home/ftp/pub.
그 폴더에 xln_<호스트>_<HHMMSS>_<YYYYMMDD>.tar.gz 가 백업 결과로 쌓인다.
→ `ls -l /var/home/ftp/pub/` 출력에서 파일명의 날짜로 가장 최근 백업을 찾는다
  (ls 의 시각은 서버 시간대라 파일명 날짜와 하루 차이 날 수 있어 파일명 기준).

판정: 백업 파일이 없으면 확인필요. 있으면 날짜와 경과 일수만 보여 준다
(며칠 지나면 확인필요로 볼지는 사용자 기준 확인 전이라 정하지 않음).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

BACKUP_DIR = "/var/home/ftp/pub/"
LIST_COMMAND = f"ls -l {BACKUP_DIR}"
_FILE = re.compile(r"\b(xln|full|os|security)_([A-Za-z0-9\-]+)_(\d{6})_(\d{8})\.tar(?:\.gz)?\b")
_LS_LINE = re.compile(r"^[-d][rwx-]{9}")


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


def item_summary(text: str, now: datetime):
    """항목별 요약 한 줄 (cm_sat.summary.ItemSummary)."""
    from ..cm_sat.summary import CHECK, OK, ItemSummary

    files = parse_listing(text)
    if not files:
        return ItemSummary(LIST_COMMAND.strip(), "백업", CHECK, 0, 1, f"{BACKUP_DIR} 에 백업 파일(xln_*.tar.gz) 없음")
    last = files[-1]
    days = (now.date() - last.when.date()).days
    ago = "오늘" if days == 0 else f"{days}일 전"
    return ItemSummary(LIST_COMMAND.strip(), "백업", OK, len(files), 0,
                       f"최근 백업 {last.when:%Y-%m-%d} ({ago}), 백업 파일 {len(files)}개")
