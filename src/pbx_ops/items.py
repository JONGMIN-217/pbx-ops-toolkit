"""SAT 이외 출력(G450·AES·SM·CTI·서버 자원·NTP·백업·인증서) → 정기점검 항목 한 줄.

정기점검 탭과 collect --analyze 가 같이 쓴다. 내용으로 알아보며, 해당 없으면 None (SAT 분석기로).
"""

from __future__ import annotations

from datetime import datetime

from .astra import mprc as astra_mprc
from .aura import status as aura_status
from .cm_shell import duplex
from .collect import backup, certs, gateways, shell
from .g450 import show as g450_show
from .linux import chrony
from .linux import resources as linux_res
from .report_fill.planner import is_cm_shell


def other_item(name: str, text: str, now: datetime, cycle: str = backup.DEFAULT_CYCLE, astra_zero_ok=None):
    """name: 파일 이름 (어느 서버의 결과인지 구분하는 데만 씀)."""
    if name.lower().startswith("cm_standby_"):
        return duplex.item_summary(text)
    judge = duplex.ACTIVE_ITEMS.get(name.lower())
    if judge and text.strip() and not shell.no_command(text):
        return judge(text)
    if backup.looks_like_listing(text):
        return backup.item_summary(text, now, cycle)
    if gateways.looks_like(text):
        return gateways.item_summary(text)
    if g450_show.looks_like_g450(text):
        return g450_show.item_summary(text)
    if astra_mprc.looks_like(text):
        return astra_mprc.item_summary(text, astra_zero_ok)
    if aura_status.looks_like(text):
        return aura_status.item_summary(text)
    if linux_res.looks_like(text):
        item = linux_res.item_summary(text)
        if is_cm_shell(name):
            item.item = "서버 자원 (CM)"
        return item
    if certs.looks_like_summary(text):
        return certs.item_summary(*certs.parse_summary(text))
    if chrony.looks_like(text):
        return chrony.item_summary(text, name)
    return None
