"""조회 명령만 허용하는 검사.

SAT: 첫 단어가 list / display / status 인 명령만 허용.
셸: 설정에 적힌 명령이라도 아래 SHELL_ALLOWED 에 있는 명령만 허용(정확히 일치 또는 허용 접두어).
"""

from __future__ import annotations

import re

SAT_ALLOWED_VERBS = ("list", "display", "status")

# 리눅스 셸에서 허용하는 조회 명령 (명령 + 인자 전체 일치 또는 접두어 + 안전한 인자)
SHELL_ALLOWED_EXACT = {
    # 웹 점검 항목에 대응하는 CM 셸 명령 (2026-12-10 사용자 확인)
    "server",       # status summary
    "statapp",      # process status
    "almdisplay",   # current alarms
    "almsummary",   # 알람 요약
    "tlscertmanage -l",  # CA 인증서 목록 (만료일은 openssl 로 따로 조회)
    # 일반 조회
    "df -h",
    "uptime",
    "free -m",
    "date",
    "hostname",
    "chronyc sources -v",
    "chronyc tracking",
    "swversion",
    "serverctl status",
    "ip addr",
    "ip route",
}
# 접두어 + 인자(영문·숫자·- _ . / 만) 허용
SHELL_ALLOWED_PREFIX = ("cat /etc/", "tail -n ", "ls -l ")

# 인증서 만료일 조회: 인증서 디렉터리의 .crt/.pem 만, 조회 옵션(-noout -subject -issuer -enddate -dates)만
_OPENSSL_X509 = re.compile(
    r"^openssl x509 -noout( -(subject|issuer|enddate|startdate|dates))+ -in "
    r"/etc/(opt/ecs/certs|aaa)/[A-Za-z0-9_\-./]+\.(crt|pem)$")

_SHELL_FORBIDDEN = re.compile(r"[;|&><`$\\\n\r]|\.\.")
_SAFE_ARGS = re.compile(r"^[A-Za-z0-9_\-./ ]*$")


class NotAllowed(ValueError):
    """허용되지 않은 명령."""


def normalize(cmd: str) -> str:
    return " ".join(cmd.split())


def check_sat(cmd: str) -> str:
    c = normalize(cmd)
    if not c:
        raise NotAllowed("빈 SAT 명령")
    verb = c.split()[0].lower()
    if verb not in SAT_ALLOWED_VERBS:
        raise NotAllowed(f"조회 명령만 허용(list/display/status): {c}")
    if _SHELL_FORBIDDEN.search(c):
        raise NotAllowed(f"허용되지 않은 문자: {c}")
    return c


def check_shell(cmd: str) -> str:
    c = normalize(cmd)
    if not c:
        raise NotAllowed("빈 셸 명령")
    if _SHELL_FORBIDDEN.search(c):
        raise NotAllowed(f"허용되지 않은 문자(; | & > < ` $ ..): {c}")
    if c in SHELL_ALLOWED_EXACT or _OPENSSL_X509.match(c):
        return c
    for p in SHELL_ALLOWED_PREFIX:
        if c.startswith(p) and _SAFE_ARGS.match(c[len(p):]):
            if p == "tail -n " and not re.match(r"^\d+ /\S+$", c[len(p):]):
                break
            return c
    raise NotAllowed(f"허용 목록에 없는 셸 명령: {c}")
