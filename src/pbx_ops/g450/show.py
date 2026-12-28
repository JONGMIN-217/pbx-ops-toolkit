"""G450 `show system` / `show mgc` / `show faults` 요약 (G450 실출력, 2026-12-14·15).

  G450-001(super)# show system
  Uptime (d,h:m:s)        : 7,01:16:19
  Model                   : G450
  Mainboard FW Vintage    : 43.9.0
  PSU #1                  : AC 400W
  Media Socket #1         : MP80 VoIP DSP Module
  FAN Tray                : Present

G450 은 ASA 로 뽑을 수 없어 SSH 화면(PuTTY 로그·복사)으로 받는다.
한 파일에 여러 명령이 이어 붙어 오면 프롬프트 줄(`이름(super)# show ...`)로 나눈다.
판정: FAN Tray 가 Present 가 아니거나 PSU 값에 fail/fault 가 있으면 확인필요.
show mgc: Registered 가 YES 아니거나 H248 Link Status 가 UP 아니면 확인필요.
show faults: 활성 고장이 있거나 ALM LED 가 켜져 있으면 확인필요.
보조 MGC 없음·PSU 1개는 흔한 구성이라 참고로만.
가동 시간 1일 미만은 '최근 재기동' 참고로만 표시. 펌웨어 버전은 판정하지 않음
(설치 후 거의 업그레이드 안 함, 사용자 확인 2026-12-09).
"""

from __future__ import annotations

import re

COMMAND = "show system"
_KV = re.compile(r"^\s*([A-Za-z].*?)\s+:\s?(.*)$")  # 키 안에 ':' 가 있어 (d,h:m:s) 앞 공백 + ':' 로 나눔
_PROMPT = re.compile(r"^\s*([\w.-]+)\((?:super|config[\w-]*)?\)#")
_UPTIME = re.compile(r"^\s*(\d+),(\d+):(\d+):(\d+)")
_BAD = re.compile(r"fail|fault|error|not ok", re.I)


_CMD_PROMPT = re.compile(r"^\s*[\w.-]+\((?:super|config[\w-]*)?\)#\s*(show\s+[\w-]+)?\s*$")
_NOT_AVAIL = "-- Not Available --"


def looks_like_show_system(text: str) -> bool:
    return "Mainboard FW Vintage" in text and re.search(r"^\s*Model\s*:\s*G4\d0", text, re.M) is not None


def looks_like_g450(text: str) -> bool:
    """show system / show mgc / show faults 중 하나라도 있으면 True."""
    return looks_like_show_system(text) or "CALL CONTROLLER STATUS" in text or "CURRENTLY ACTIVE FAULTS" in text


def split_commands(text: str) -> dict[str, str]:
    """프롬프트 줄로 명령별 출력 나누기. 프롬프트가 없으면 내용으로 명령을 짐작한다."""
    parts: dict[str, list[str]] = {}
    current = ""
    for line in text.replace("\r", "").splitlines():
        m = _CMD_PROMPT.match(line)
        if m:
            current = " ".join(m.group(1).split()).lower() if m.group(1) else current
            parts.setdefault(current, [])
            continue
        parts.setdefault(current, []).append(line)
    out = {k: "\n".join(v) for k, v in parts.items()}
    loose = out.pop("", "")
    if loose.strip():  # 프롬프트 없이 붙여 넣은 경우
        for cmd, ok in (("show system", looks_like_show_system(loose)),
                        ("show mgc", "CALL CONTROLLER STATUS" in loose),
                        ("show faults", "CURRENTLY ACTIVE FAULTS" in loose)):
            if ok:
                out.setdefault(cmd, loose)
    return out


def host_name(text: str) -> str:
    for line in text.replace("\r", "").splitlines():
        m = _PROMPT.match(line)
        if m:
            return m.group(1)
    return ""


def parse_mgc(text: str) -> dict:
    """show mgc: registered, controller, sw_version, link, encryption, primary[], secondary[], sls."""
    d: dict = {"primary": [], "secondary": []}
    keys = {"Registered": "registered", "Controller": "controller", "SW Version": "sw_version",
            "H248 Link Status": "link", "H248 Link Encryption": "encryption", "Gateway Mode": "mode"}
    section = None
    for raw in text.replace("\r", "").splitlines():
        line = raw.strip()
        if line.startswith("PRIMARY MGC HOST"):
            section = "primary"
            continue
        if line.startswith("SECONDARY MGC HOST"):
            section = "secondary"
            continue
        if line.startswith("sls "):
            d["sls"] = line.split(None, 1)[1]
            section = None
            continue
        m = re.match(r"^([A-Za-z][\w ]*?)\s*:\s*(.*)$", line)
        if m and m.group(1) in keys:
            d[keys[m.group(1)]] = m.group(2).strip()
            continue
        if section and line and not line.startswith(("IPv4", "---")):
            addr = line[:20].strip()
            if addr and addr != _NOT_AVAIL:
                d[section].append(addr)
    return d


def parse_faults(text: str) -> dict:
    """show faults: faults[](활성 고장 줄), indications[](알람 표시 줄), led('on'/'off'/'')."""
    d: dict = {"faults": [], "indications": [], "led": "", "read": False}  # read: 고장 목록 화면을 읽었는지
    section = None
    for raw in text.replace("\r", "").splitlines():
        line = raw.strip()
        if not line or line.startswith("---") or line == "Done!":
            continue
        if line.startswith("CURRENTLY ACTIVE FAULTS"):
            section = "faults"
            d["read"] = True
            continue
        if line.startswith("Current Alarm Indications"):
            section = "indications"
            m = re.search(r"ALM LED is (\w+)", line)
            d["led"] = m.group(1).lower() if m else ""
            continue
        if section == "faults" and re.fullmatch(r"--.*--", line):
            continue  # '-- Hardware Faults --' 같은 묶음 제목
        if section == "faults" and line != "No Fault Messages":
            d["faults"].append(line)
        elif section == "indications" and line != "None":
            d["indications"].append(line)
    return d


def parse_show_system(text: str) -> dict:
    """{키: 값} + host(프롬프트의 장비 이름). 키는 화면 글자 그대로 (예: 'PSU #1')."""
    out: dict[str, str] = {}
    for line in text.replace("\r", "").splitlines():
        m = _PROMPT.match(line)
        if m:
            out.setdefault("host", m.group(1))
            continue
        m = _KV.match(line)
        if m:
            out[m.group(1).strip()] = m.group(2).strip()
    return out


def uptime_days(value: str) -> float | None:
    m = _UPTIME.match(value or "")
    if not m:
        return None
    d, h, mi, s = (int(x) for x in m.groups())
    return d + (h * 3600 + mi * 60 + s) / 86400


def _system_parts(info: dict, problems: list[str]) -> list[str]:
    fan = info.get("FAN Tray")
    if fan is not None and fan.lower() != "present":
        problems.append(f"FAN Tray {fan}")
    psus = {k: v for k, v in info.items() if k.startswith("PSU")}
    for k, v in psus.items():
        if _BAD.search(v):
            problems.append(f"{k} {v}")
    present_psu = [v for v in psus.values() if v and "not present" not in v.lower()]
    sockets = [v for k, v in info.items() if k.startswith("Media Socket") and v and "not present" not in v.lower()]
    parts = [f"{info.get('Model', 'G450')} FW {info.get('Mainboard FW Vintage', '?')}"]
    days = uptime_days(info.get("Uptime (d,h:m:s)", ""))
    if days is not None:
        parts.append("가동 1일 미만 (최근 재기동, 참고)" if days < 1 else f"가동 {int(days)}일")
    parts.append(f"PSU {len(present_psu)}개")
    if sockets:
        names: dict[str, int] = {}
        for s_ in sockets:
            n = s_.replace(" VoIP DSP Module", "")
            names[n] = names.get(n, 0) + 1
        parts.append(", ".join(f"{n}×{c}" if c > 1 else n for n, c in names.items()))
    if fan is not None and not any(p.startswith("FAN") for p in problems):
        parts.append("FAN 정상")
    return parts


def _mgc_parts(mgc: dict, problems: list[str]) -> list[str]:
    reg = mgc.get("registered", "").upper()
    link = mgc.get("link", "").upper()
    if reg != "YES":
        problems.append(f"MGC 미등록(Registered {reg or '?'})")
    if link != "UP":
        problems.append(f"H.248 링크 {link or '?'}")
    if reg == "YES" and link == "UP":
        enc = mgc.get("encryption")
        text = "MGC 등록 (H.248 UP" + (f", {enc}" if enc else "") + ")"
    else:
        text = "MGC 상태 확인필요"
    if not mgc.get("secondary"):
        text += ", 보조 MGC 없음 (참고)"
    return [text]


def _fault_parts(faults: dict, problems: list[str]) -> list[str]:
    if not faults["read"]:
        problems.append("show faults 결과를 읽지 못함")
        return []
    if not faults["led"]:
        problems.append("ALM LED 상태를 읽지 못함")
    if faults["faults"]:
        problems.append(f"활성 고장 {len(faults['faults'])}건: " + "; ".join(faults["faults"][:3]))
    if faults["led"] == "on":
        problems.append("ALM LED 켜짐")
    return [] if faults["faults"] else ["고장 없음"]


def item_summary(text: str):
    """정기점검 항목 한 줄 (cm_sat.summary.ItemSummary). show system/mgc/faults 중 있는 것만 반영."""
    from ..cm_sat.summary import CHECK, OK, ItemSummary

    cmds = split_commands(text)
    host = host_name(text)
    problems: list[str] = []
    parts: list[str] = []
    model = "G450"
    if "show system" in cmds:
        info = parse_show_system(cmds["show system"])
        model = info.get("Model", model)
        parts += _system_parts(info, problems)
        if "FAN Tray" not in info:
            problems.append("show system 의 FAN 상태를 읽지 못함")
    if "show mgc" in cmds:
        parts += _mgc_parts(parse_mgc(cmds["show mgc"]), problems)
    if "show faults" in cmds:
        faults = parse_faults(cmds["show faults"])
        if any("fan" in f.lower() for f in faults["faults"]) and "FAN 정상" in parts:
            parts.remove("FAN 정상")  # FAN Tray 는 꽂혀 있어도 고장일 수 있음
        parts += _fault_parts(faults, problems)
    used = [c for c in ("show system", "show mgc", "show faults") if c in cmds]
    missing = [c for c in ("show system", "show mgc", "show faults") if c not in cmds]
    if missing:
        problems.append(", ".join(missing) + " 결과 없음")
    command = "show " + "/".join(c.split()[1] for c in used) if used else COMMAND
    label = f"{model} 장비 ({host})" if host else f"{model} 장비"
    detail = ", ".join(parts)
    if problems:
        return ItemSummary(command, label, CHECK, 1, len(problems), detail + " — " + ", ".join(problems))
    return ItemSummary(command, label, OK, 1, 0, detail)
