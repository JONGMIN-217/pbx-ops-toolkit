"""붙여 넣은 SAT 텍스트를 정리하고 명령별 구간으로 나눈다.

처리하는 것
- 줄바꿈(\r\n) 정리, 끝 공백 제거
- '#'로 시작하는 주석 줄 (가상 샘플 표시 등) 제거
- 페이지 넘김 안내, "Command successfully completed" 같은 잡음 제거
- 명령 에코 줄(list station ... Page 1)과 화면 제목(STATIONS 등)으로 구간 분리
- 여러 페이지로 나뉜 같은 명령은 하나로 합침
"""

from __future__ import annotations

import re

from .models import Section
from .parsers import aesvcs, systime

# 화면 제목 -> 명령 키
TITLES: dict[str, str] = {
    "STATIONS": "list station",
    "TRUNK GROUP STATUS": "status trunk",
    "ALARM REPORT": "display alarms",
    "REGISTERED IP STATIONS": "list registered-ip-stations",
    "TRUNK GROUPS": "list trunk-group",
    "GATEWAY STATUS": "status media-gateways",
    "SYSTEM CAPACITY": "display capacity",
    "SOFTWARE VERSION": "list configuration software",
    "OCCUPANCY SUMMARY MEASUREMENTS": "list measurements occupancy summary",
    "TEST RESULTS": "test results",
}

# 명령 별칭 -> 명령 키 (SAT 는 약어 입력을 허용하므로 흔한 약어를 받는다)
COMMAND_ALIASES: dict[str, str] = {
    "list station": "list station",
    "list stations": "list station",
    "status trunk": "status trunk",
    "display alarms": "display alarms",
    "display alarm": "display alarms",
    "list registered-ip-stations": "list registered-ip-stations",
    "list registered": "list registered-ip-stations",
    "list trunk-group": "list trunk-group",
    "list trunk-groups": "list trunk-group",
    "status media-gateways": "status media-gateways",
    "status media-gateway": "status media-gateways",
    "display capacity": "display capacity",
    "status health": "status health",
    "list configuration": "list configuration software",  # list configuration software (long)
    "list measurements": "list measurements occupancy summary",  # 지금은 occupancy summary 만 해석
    "test license": "test results",
    "display time": systime.TIME,
}

# CLI --type 용 짧은 이름
SHORT_TYPES: dict[str, str] = {
    "station": "list station",
    "trunk": "status trunk",
    "alarms": "display alarms",
    "regip": "list registered-ip-stations",
    "trunkgroup": "list trunk-group",
    "mg": "status media-gateways",
    "capacity": "display capacity",
    "health": "status health",
    "software": "list configuration software",
    "occupancy": "list measurements occupancy summary",
    "test": "test results",
    "aeslink": aesvcs.LINK,
    "aescti": aesvcs.CTI,
    "aesif": aesvcs.INTERFACE,
    "time": systime.TIME,
    "save": systime.SAVE,
}

_PAGE_SUFFIX = re.compile(r"\s+Page\s+\d+(\s+of\s+\d+)?\s*$", re.I)
_CMD_ECHO = re.compile(r"^\s*(?:command:\s*)?(list|status|display|test)\s+([\w-]+)\s*(.*)$", re.I)
# 제목 없이 열 머리글만 있는 경우(리포트 내보내기 첫 페이지 등) 머리글로 명령 판별
HEADER_SIGNATURES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^\s*Ext/\s+Port/\s+Name/"), "list station"),
    (re.compile(r"^\s*Port\s+(Mtce|Maintenance)\s+On\b"), "display alarms"),
    (re.compile(r"^\s*The following options control which alarms", re.I), "display alarms"),  # 조회 옵션 화면
    (re.compile(r"^\s*Member\s+Port\s+Service State"), "status trunk"),
    (re.compile(r"^\s*Station Ext\s+Set Type/"), "list registered-ip-stations"),
    (re.compile(r"^\s*Grp\s+No\.\s+Out Que"), "list trunk-group"),
    (re.compile(r"^\s*No\.\s+TAC\s+Group Type\s+Group Name"), "list trunk-group"),
    (re.compile(r"^\s*BUSY-OUT SUMMARY\s+H\.248 LINK SUMMARY"), "status media-gateways"),
    (re.compile(r"^\s*AAR/ARS\s+-{5,}"), "display capacity"),  # 첫 페이지 (제목 줄 없음)
    (re.compile(r"^\s*OCC:\s*\d+%"), "status health"),
    (re.compile(r"^\s*Cab\s+EmTr\s+Maj\s+Min\s+Wrn"), "status health"),
    (re.compile(r"^\s*Port\s+Mtce Name\s+Alt\. Name\s+Test No\.", re.I), "test results"),  # test license 등
    (re.compile(r"^\s*Srvr/\s+AE Services"), aesvcs.LINK),
    (re.compile(r"^\s*CTI\s+Version\s+Mnt"), aesvcs.CTI),
    (re.compile(r"^\s*Local Node\s+Enabled\?"), aesvcs.INTERFACE),
    (re.compile(r"^\s*Day of the Week:"), systime.TIME),
    (re.compile(r"^\s*Command Completion Status\s+Error Code"), systime.SAVE),
]

_NOISE = [
    re.compile(r"Voice System name:", re.I),
    re.compile(r"^\s*Switch Name:", re.I),  # measurements 화면 머리 (시스템 이름)
    re.compile(r"command successfully completed", re.I),
    re.compile(r"press\s+CANCEL\s+to\s+quit", re.I),
    re.compile(r"^\s*Page\s+\d+(\s+of\s+\d+)?\s*$", re.I),
]


def clean_lines(text: str) -> list[str]:
    out: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.rstrip().expandtabs(8)
        if line.lstrip().startswith("#"):
            continue
        if "Voice System name:" in line and "BUSYOUT" in line:
            # status health 둘째 줄: 시스템 이름은 버리고 로그인·busy-out 수는 남긴다
            line = "    " + line[line.index("Logins:") if "Logins:" in line else line.index("BUSYOUT"):]
            out.append(line)
            continue
        if any(p.search(line) for p in _NOISE):
            continue
        out.append(line)
    return out


def _match_command(line: str) -> tuple[str, str] | None:
    body = _PAGE_SUFFIX.sub("", line)
    m = _CMD_ECHO.match(body)
    if not m:
        return None
    verb, obj, rest = m.group(1).lower(), m.group(2).lower(), m.group(3).strip()
    if verb == "status" and obj in ("aes", "aesvcs"):  # 명령 이름이 세 단어
        key = aesvcs.command_key(rest)
    else:
        key = COMMAND_ALIASES.get(f"{verb} {obj}")
    if key is None:
        return None
    return key, rest


def split_sections(text: str, forced_command: str | None = None) -> list[Section]:
    """텍스트를 명령별 Section 목록으로 나눈다.

    forced_command 가 있으면 제목/에코가 없어도 전체를 그 명령으로 본다.
    """
    lines = clean_lines(text)
    sections: list[Section] = []
    current: Section | None = None
    pending_args = ""

    def start(cmd: str, args: str) -> Section:
        # 같은 명령이 바로 이어지면 (페이지 넘김) 합친다
        if sections and sections[-1].command == cmd and (not args or sections[-1].args == args):
            return sections[-1]
        sec = Section(command=cmd, args=args)
        sections.append(sec)
        return sec

    for line in lines:
        echo = _match_command(line)
        if echo:
            cmd, pending_args = echo
            current = start(cmd, pending_args)
            continue
        title_cmd = TITLES.get(line.strip())
        if title_cmd:
            args = pending_args if current is not None and current.command == title_cmd else ""
            current = start(title_cmd, args)
            continue
        sig_cmd = next((cmd for pat, cmd in HEADER_SIGNATURES if pat.match(line)), None)
        if sig_cmd and (current is None or current.command != sig_cmd):
            current = start(sig_cmd, "")
        if current is None:
            if forced_command:
                current = start(forced_command, "")
            else:
                continue  # 어떤 명령인지 모르는 앞부분은 버린다
        current.lines.append(line)

    if forced_command:
        for sec in sections:
            sec.command = forced_command
    return sections
