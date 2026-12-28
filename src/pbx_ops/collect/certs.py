"""CM 인증서 만료일 수집.

tlscertmanage -l 은 CA 인증서 경로와 issuer 만 보여 주고 만료일이 없다 (2026-12-10 사내 CM 확인).
→ 목록에서 경로를 뽑아 파일마다 `openssl x509 -noout -subject -enddate -in <경로>` 로 만료일을 읽는다.
서버/애플리케이션(ID) 인증서: 저장소마다 /etc/opt/ecs/certs/<저장소>/ID/ 에 있음 (CA·ID·private 구조, private 은 권한 없음).
→ tlscertmanage -l 에 나온 저장소마다 `ls -l <저장소>/ID/` 로 파일 이름을 찾아 같은 방식으로 읽는다.
openssl 명령도 safety 허용 목록(인증서 디렉터리의 .crt/.pem 만, 조회 옵션만)을 거친다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

LIST_COMMAND = "tlscertmanage -l"
# ID 폴더에서 점검하지 않는 파일: default.crt 는 설치 기본 인증서로 사용 안 함.
# 모든 사이트가 SMGR 발급 인증서를 server.crt 로 올려 사용 (2026-12-10 사용자 확인)
SKIP_ID_FILES = {"default.crt"}
_PATH = re.compile(r"^\s*\d+\.\s+(/\S+\.(?:crt|pem))\s*$", re.M)
_REPO = re.compile(r"(/etc/opt/ecs/certs/[A-Za-z0-9_\-]+)/CA\b")
_LS_FILE = re.compile(r"^-\S+\s+.*\s(\S+\.(?:crt|pem))\s*$", re.M)
_ENDDATE = re.compile(r"notAfter=(.+)")
_SUBJECT = re.compile(r"subject=\s*(.+)")


def cert_paths(list_output: str) -> list[str]:
    seen, out = set(), []
    for p in _PATH.findall(list_output):
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def id_dirs(list_output: str) -> list[str]:
    """tlscertmanage -l 에 나온 저장소(CA 가 없다고 나온 저장소 포함)의 ID 폴더."""
    seen, out = set(), []
    for repo in _REPO.findall(list_output):
        if repo not in seen:
            seen.add(repo)
            out.append(repo + "/ID/")
    return out


def ls_command(directory: str) -> str:
    return f"ls -l {directory}"


def ls_cert_files(directory: str, ls_output: str) -> list[str]:
    return [directory + name for name in _LS_FILE.findall(ls_output) if name not in SKIP_ID_FILES]


def ls_error(ls_output: str) -> str:
    """폴더를 읽지 못했다는 메시지 (없으면 빈칸). 폴더가 없는 저장소는 인증서가 없는 것이라 오류가 아니다."""
    return next((ln.strip() for ln in ls_output.splitlines()
                 if ln.startswith("ls:") and "No such file" not in ln), "")


def date_command(path: str) -> str:
    return f"openssl x509 -noout -subject -enddate -in {path}"


@dataclass
class CertDate:
    path: str
    subject: str = ""
    kind: str = "CA"  # CA | ID(서버/애플리케이션) | 체인(ID 폴더의 *chain*.crt)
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
             f"# 제외: ID 폴더의 {', '.join(sorted(SKIP_ID_FILES))} (사용 안 함, 웹은 SMGR 발급 server.crt 사용)",
             "만료일      남은일수  판정      구분  경로 | subject"]
    for c in sorted(certs, key=lambda x: (x.not_after is None, x.not_after or now)):
        if c.not_after is None:
            lines.append(f"{'-':<11} {'-':>8}  읽기실패  {c.kind:<4}  {c.path} | {c.error}")
            continue
        d = c.days_left(now)
        judge = "만료" if d < 0 else ("확인필요" if d <= warn_days else "OK")
        lines.append(f"{c.not_after:%Y-%m-%d}  {d:>8}  {judge:<8}  {c.kind:<4}  {c.path} | {c.subject}")
    return "\n".join(lines) + "\n"


_ROW = re.compile(r"^(\d{4}-\d\d-\d\d|-)\s+(-?\d+|-)\s+(\S+)\s+(CA|ID|체인)\s+(\S+) \| ?(.*)$")
_BASE = re.compile(r"^# 인증서 만료일 \((\d{4}-\d\d-\d\d) 기준")


def looks_like_summary(text: str) -> bool:
    return bool(_BASE.match(text))


def parse_summary(text: str) -> tuple[list[CertDate], datetime]:
    """summary() 로 저장한 파일을 다시 읽는다: (인증서 목록, 수집한 날)."""
    m = _BASE.match(text)
    if not m:
        raise ValueError("인증서 만료일 파일이 아님")
    out = []
    for line in text.splitlines():
        r = _ROW.match(line)
        if r:
            day, _, _, kind, path, rest = r.groups()
            c = CertDate(path, kind=kind)
            if day == "-":
                c.error = rest
            else:
                c.not_after, c.subject = datetime.strptime(day, "%Y-%m-%d"), rest
            out.append(c)
    return out, datetime.strptime(m.group(1), "%Y-%m-%d")


def item_summary(certs: list[CertDate], now: datetime, warn_days: int = 90):
    """분석 결과 '항목별 요약'에 넣을 인증서 한 줄 (OK / 확인필요)."""
    from ..cm_sat.summary import CHECK, OK, ItemSummary

    dated = sorted((c for c in certs if c.not_after), key=lambda c: c.not_after)
    failed = [c for c in certs if c.not_after is None]
    near = [c for c in dated if c.days_left(now) <= warn_days]
    parts = [f"인증서 {len(certs)}개"]
    if dated:
        first = dated[0]
        where = "/".join(first.path.split("/")[-3:])  # 예: web443/ID/server.crt
        parts.append(f"가장 빠른 만료 {first.not_after:%Y-%m-%d} ({first.kind} {where}, {first.days_left(now)}일)")
    if near:
        parts.append(f"{warn_days}일 이내 {len(near)}개")
    if failed:
        parts.append(f"읽기 실패 {len(failed)}개")
    issues = len(near) + len(failed) + (not certs)  # 읽은 인증서가 없으면 OK 가 아님
    return ItemSummary(LIST_COMMAND + " + openssl", "인증서", CHECK if issues else OK, len(certs), issues,
                       ", ".join(parts))
