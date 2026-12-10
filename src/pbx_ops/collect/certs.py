"""CM 인증서 만료일 수집.

tlscertmanage -l 은 CA 인증서 경로와 issuer 만 보여 주고 만료일이 없다 (2026-12-10 사내 CM 확인).
→ 목록에서 경로를 뽑아 파일마다 `openssl x509 -noout -subject -enddate -in <경로>` 로 만료일을 읽는다.
openssl 명령도 safety 허용 목록(인증서 디렉터리의 .crt/.pem 만, 조회 옵션만)을 거친다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

LIST_COMMAND = "tlscertmanage -l"
_PATH = re.compile(r"^\s*\d+\.\s+(/\S+\.(?:crt|pem))\s*$", re.M)
_ENDDATE = re.compile(r"notAfter=(.+)")
_SUBJECT = re.compile(r"subject=\s*(.+)")


def cert_paths(list_output: str) -> list[str]:
    seen, out = set(), []
    for p in _PATH.findall(list_output):
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def date_command(path: str) -> str:
    return f"openssl x509 -noout -subject -enddate -in {path}"


@dataclass
class CertDate:
    path: str
    subject: str = ""
    not_after: datetime | None = None
    error: str = ""

    def days_left(self, now: datetime) -> int | None:
        return None if self.not_after is None else (self.not_after - now).days


def parse_openssl(path: str, text: str) -> CertDate:
    c = CertDate(path)
    m = _SUBJECT.search(text)
    if m:
        c.subject = m.group(1).strip()
    m = _ENDDATE.search(text)
    if not m:
        c.error = text.strip().splitlines()[-1] if text.strip() else "출력 없음"
        return c
    raw = " ".join(m.group(1).split()).replace(" GMT", "")
    try:
        c.not_after = datetime.strptime(raw, "%b %d %H:%M:%S %Y")  # 예: Dec 10 02:00:00 2036
    except ValueError:
        c.error = f"날짜 형식 확인 필요: {m.group(1).strip()}"
    return c


def summary(certs: list[CertDate], now: datetime, warn_days: int = 90) -> str:
    lines = [f"# 인증서 만료일 ({now:%Y-%m-%d} 기준, {warn_days}일 이내는 '확인 필요')",
             "만료일      남은일수  판정      경로 | subject"]
    for c in sorted(certs, key=lambda x: (x.not_after is None, x.not_after or now)):
        if c.not_after is None:
            lines.append(f"{'-':<11} {'-':>8}  읽기실패  {c.path} | {c.error}")
            continue
        d = c.days_left(now)
        judge = "만료" if d < 0 else ("확인필요" if d <= warn_days else "OK")
        lines.append(f"{c.not_after:%Y-%m-%d}  {d:>8}  {judge:<8}  {c.path} | {c.subject}")
    return "\n".join(lines) + "\n"
