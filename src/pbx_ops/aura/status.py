"""AES / SM `swversion` + `statapp` 요약 (실출력, 2026-12-16).

AES statapp:  AESVCS : active (running)   ...   PRIMARY WEBLM: reachable
SM  statapp:  Watchdog          1/  1 UP   (떠 있는 수/전체 수, 상태)

한 파일에 프롬프트(`[계정@호스트 ~]$ 명령`)로 여러 명령이 이어 붙어 와도 나눠 읽는다.
판정: AES 서비스가 active (running) 아니거나 WebLM 이 reachable 아님 → 확인필요.
      SM(및 같은 형식) 프로세스가 n/m 에서 n < m 이거나 UP 아님 → 확인필요.
"""

from __future__ import annotations

import re

_PROMPT = re.compile(r"^\s*\[[^@\]\s]+@([\w.-]+)[^\]]*\][$#]\s*(\S.*)?$")
_AES_SVC = re.compile(r"^\s*([A-Z][\w.]*(?: [A-Z][\w.]*)*)\s*:\s*(.+?)\s*$")
_SM_PROC = re.compile(r"^\s*([\w.-]+)\s+(\d+)\s*/\s*(\d+)\s+(\w+)\s*$")
_KV = re.compile(r"^\s*([A-Za-z][\w ./()-]*?)\s*:\s*(.+?)\s*$")


def split_commands(text: str) -> tuple[str, dict[str, str]]:
    """(호스트, {명령: 출력}). 프롬프트가 없으면 내용으로 짐작."""
    host, current = "", ""
    parts: dict[str, list[str]] = {}
    for line in text.replace("\r", "").splitlines():
        m = _PROMPT.match(line)
        if m:
            host = host or m.group(1)
            if m.group(2):
                current = m.group(2).split()[0]
                parts.setdefault(current, [])
            continue
        parts.setdefault(current, []).append(line)
    out = {k: "\n".join(v) for k, v in parts.items()}
    loose = out.pop("", "")
    if loose.strip():
        if "Software Version Inventory" in loose or "Application Enablement Services" in loose:
            out.setdefault("swversion", loose)
        if _sm_procs(loose) or _aes_services(loose):
            out.setdefault("statapp", loose)
    return host, out


def product(text: str, cmds: dict[str, str]) -> str:
    sw = cmds.get("swversion", "")
    if "Application Enablement Services" in sw:
        return "AES"
    if "Session Manager" in sw:
        return "SM"
    st = cmds.get("statapp", "")
    if "AESVCS" in st:
        return "AES"
    if re.search(r"^\s*(cassandra|WebSphere|CDRService)\s+\d+\s*/", st, re.M):
        return "SM"
    return "서버"


def looks_like(text: str) -> bool:
    _, cmds = split_commands(text)
    return product(text, cmds) in ("AES", "SM")


def _aes_services(text: str) -> list[tuple[str, str]]:
    out = []
    for line in text.splitlines():
        m = _AES_SVC.match(line)
        if m and ("active" in m.group(2) or "reachable" in m.group(2) or "inactive" in m.group(2)
                  or "failed" in m.group(2) or "dead" in m.group(2)):
            out.append((m.group(1).strip(), m.group(2).strip()))
    return out


def _sm_procs(text: str) -> list[tuple[str, int, int, str]]:
    out = []
    for line in text.splitlines():
        m = _SM_PROC.match(line)
        if m:
            out.append((m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)))
    return out


def version(prod: str, sw: str) -> str:
    kv = {}
    for line in sw.splitlines():
        m = _KV.match(line)
        if m:
            kv.setdefault(m.group(1).strip(), m.group(2).strip())
    if prod == "AES":
        return kv.get("Version", "")
    if prod == "SM":
        return kv.get("Release", "")
    return ""


def item_summary(text: str):
    from ..cm_sat.summary import CHECK, OK, ItemSummary

    host, cmds = split_commands(text)
    prod = product(text, cmds)
    label = f"{prod} ({host})" if host else prod
    used = [c for c in ("swversion", "statapp") if c in cmds]
    command = "/".join(used) or "statapp"
    parts, problems = [], []
    ver = version(prod, cmds.get("swversion", ""))
    if ver:
        parts.append(f"{prod} {ver}")
    st = cmds.get("statapp", "")
    count = 0
    if prod == "AES" and st:
        svcs = _aes_services(st)
        count = len([n for n, _ in svcs if "WEBLM" not in n.upper()])
        bad = [f"{n} {s}" for n, s in svcs if not ("WEBLM" in n.upper() and s == "reachable")
               and s != "active (running)"]
        svc = [n for n, _ in svcs if "WEBLM" not in n.upper()]
        parts.append(f"서비스 {len(svc) - sum(1 for b in bad if 'WEBLM' not in b.upper())}/{len(svc)} 실행")
        weblm = [s for n, s in svcs if "WEBLM" in n.upper()]
        if weblm:
            parts.append(f"WebLM {weblm[0]}")
        problems += bad
    elif st:
        procs = _sm_procs(st)
        count = len(procs)
        bad = [f"{n} {a}/{b} {s}" for n, a, b, s in procs if a < b or s.upper() != "UP"]
        parts.append(f"프로세스 {len(procs) - len(bad)}/{len(procs)} UP")
        problems += bad
    if st and not count:
        problems.append("statapp 결과를 읽지 못함 (출력 형식 확인)")
    if not st:
        problems.append("statapp 결과 없음 (버전만 확인)")
    detail = ", ".join(parts)
    if problems:
        return ItemSummary(command, label, CHECK, count, len(problems), detail + " — 확인: " + ", ".join(problems))
    return ItemSummary(command, label, OK, count, 0, detail)
