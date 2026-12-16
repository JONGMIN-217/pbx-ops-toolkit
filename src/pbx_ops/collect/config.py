"""수집 설정 파일(INI). 점검 PC 로컬에만 두고 레포에는 예시만 둔다.

[site]
name = site-a
host = 192.0.2.10
port = 5022          ; SAT 접속 포트 (CM 기본 5022)
shell_port = 22      ; 리눅스 셸 접속 포트
username = inspector
host_key = ask       ; ask | accept-new | strict
cycle = monthly      ; 점검 주기 monthly(매월) | quarterly(분기) — 백업 확인 기준 3개월/6개월

[sat]
terminal = sunt      ; SAT 터미널 타입 (sunt: 화면 방식, 사내 CM 확인 / ossi: 지원 장비만)
next_page_key = esc[18~   ; 다음 페이지 키 (PuTTY 기본 F7). esc 는 ESC 문자
commands =
    list station
    display alarms

[shell]
commands =
    df -h

[astra]
zero_ok = ham, dbproxy   ; Astra CTI: 이 사이트에서 쓰지 않아 0(미기동)이어도 되는 프로세스

비밀번호는 설정 파일에 쓰지 않는다 (실행 시 입력 또는 환경변수).
"""

from __future__ import annotations

import configparser
from dataclasses import dataclass, field
from pathlib import Path

from . import backup, safety

HOST_KEY_MODES = ("ask", "accept-new", "strict")
TERMINALS = ("sunt", "ossi")


def _key(value: str) -> str:
    """설정의 키 표기(esc[18~)를 실제 문자열로."""
    v = value.strip()
    return "\x1b" + v[3:] if v.lower().startswith("esc") else v


@dataclass
class SiteConfig:
    name: str
    host: str
    username: str
    port: int = 5022
    shell_port: int = 22
    host_key: str = "ask"
    terminal: str = "sunt"
    next_page_key: str = "\x1b[18~"
    cancel_key: str = "\x1b[11~"
    timeout: float = 30.0
    sat_commands: list[str] = field(default_factory=list)
    shell_commands: list[str] = field(default_factory=list)
    cycle: str = "monthly"  # 점검 주기 (backup.CYCLES)
    astra_zero_ok: list[str] = field(default_factory=list)  # Astra CTI: 0(미기동)이어도 되는 프로세스


class ConfigError(ValueError):
    pass


def _words(value: str) -> set[str]:
    """'ham, dbproxy' → {'ham', 'dbproxy'} (쉼표·공백 구분, 소문자)."""
    return {w.strip().lower() for w in value.replace(",", " ").split() if w.strip()}


def _lines(value: str) -> list[str]:
    return [ln.strip() for ln in value.splitlines() if ln.strip() and not ln.strip().startswith(("#", ";"))]


def parse_config(text: str) -> SiteConfig:
    cp = configparser.ConfigParser(inline_comment_prefixes=(";", "#"), interpolation=None)
    cp.read_string(text)
    if not cp.has_section("site"):
        raise ConfigError("[site] 섹션이 없습니다")
    s = cp["site"]
    for key in ("name", "host", "username"):
        if not s.get(key, "").strip():
            raise ConfigError(f"[site] {key} 값이 필요합니다")
    if "password" in s:
        raise ConfigError("설정 파일에 password 를 쓰지 마세요 (실행 시 입력 또는 환경변수)")
    host_key = s.get("host_key", "ask").strip()
    if host_key not in HOST_KEY_MODES:
        raise ConfigError(f"host_key 는 {', '.join(HOST_KEY_MODES)} 중 하나")
    name = s["name"].strip()
    if not all(ch.isalnum() or ch in "-_" for ch in name):
        raise ConfigError("site name 은 영문·숫자·-_ 만 (폴더명으로 사용)")

    sat = cp["sat"] if cp.has_section("sat") else {}
    shell = cp["shell"] if cp.has_section("shell") else {}
    errors = []
    sat_cmds, shell_cmds = [], []
    for c in _lines(sat.get("commands", "")):
        try:
            sat_cmds.append(safety.check_sat(c))
        except safety.NotAllowed as e:
            errors.append(f"[sat] {e}")
    for c in _lines(shell.get("commands", "")):
        try:
            shell_cmds.append(safety.check_shell(c))
        except safety.NotAllowed as e:
            errors.append(f"[shell] {e}")
    terminal = (sat.get("terminal", "sunt") or "sunt").strip().lower()
    if terminal not in TERMINALS:
        errors.append(f"[sat] terminal 은 {', '.join(TERMINALS)} 중 하나")
    try:
        cycle = backup.normalize_cycle(s.get("cycle", ""))
    except ValueError as e:
        errors.append(f"[site] {e}")
    if errors:
        raise ConfigError("\n".join(errors))
    if not sat_cmds and not shell_cmds:
        raise ConfigError("실행할 명령이 없습니다 ([sat] / [shell] commands)")
    try:
        return SiteConfig(
            name=name,
            host=s["host"].strip(),
            username=s["username"].strip(),
            port=int(s.get("port", "5022")),
            shell_port=int(s.get("shell_port", "22")),
            host_key=host_key,
            terminal=terminal,
            next_page_key=_key(sat.get("next_page_key", "esc[18~")),
            cancel_key=_key(sat.get("cancel_key", "esc[11~")),
            timeout=float(s.get("timeout", "30")),
            sat_commands=sat_cmds,
            shell_commands=shell_cmds,
            cycle=cycle,
            astra_zero_ok=sorted(_words(cp.get("astra", "zero_ok", fallback=""))),
        )
    except ValueError as e:
        raise ConfigError(f"숫자 값 오류: {e}") from e


def load_config(path: str | Path) -> SiteConfig:
    data = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            return parse_config(data.decode(enc))
        except UnicodeDecodeError:
            continue
    raise ConfigError("설정 파일 인코딩을 읽을 수 없습니다 (UTF-8 또는 CP949)")
