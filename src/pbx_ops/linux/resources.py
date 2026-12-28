"""리눅스 서버 자원 요약: `top -n 1` / `free -h` / `df -h` (CTI·녹취 점검서의 CPU·메모리·디스크 행).

procps-ng 표준 출력 형식 기준 (가상 샘플, 실샘플 확인 전):
  %Cpu(s):  2.3 us,  1.0 sy,  0.0 ni, 96.4 id,  0.2 wa,  0.0 hi,  0.1 si,  0.0 st
  Mem:           15Gi       3.1Gi       9.8Gi  ...
  Filesystem      Size  Used Avail Use% Mounted on
  /dev/sdb1       200G  118G   83G  59% /data

한 파일에 프롬프트(`[계정@호스트 ~]$ 명령`)로 여러 명령이 이어 붙어 와도 나눠 읽는다.
판정(잠정): CPU 사용 90% 이상, 메모리 사용 90% 이상, 디스크 Use% 90% 이상 → 확인필요.
"""

from __future__ import annotations

import re

CPU_WARN = 90.0
MEM_WARN = 0.9
DISK_WARN = 90
# 점검 대상이 아닌 가상 파일시스템
_PSEUDO_FS = ("tmpfs", "devtmpfs", "overlay", "shm", "udev", "none")

_PROMPT = re.compile(r"^\s*\[[^@\]\s]+@([\w.-]+)[^\]]*\][$#]\s*(\S.*)?$")
_CPU = re.compile(r"^%?Cpu\(s\):\s*(.*)$")
_CPU_FIELD = re.compile(r"([\d.]+)\s*%?\s*(us|sy|ni|id|wa|hi|si|st)\b")
_MEM = re.compile(r"^\s*Mem:\s+(\S+)\s+(\S+)\s+(\S+)(?:\s+(\S+)\s+(\S+)\s+(\S+))?")
_DF_HEAD = re.compile(r"^\s*Filesystem\s+(?:Size|1K-blocks)\s+Used\s+Avail(?:able)?\s+Use%\s+Mounted on", re.I)
_DF_ROW = re.compile(r"^\s*(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\d+)%\s+(/\S*)\s*$")
_UNIT = {"": 1, "B": 1, "K": 1024, "KI": 1024, "M": 1024 ** 2, "MI": 1024 ** 2, "G": 1024 ** 3, "GI": 1024 ** 3,
         "T": 1024 ** 4, "TI": 1024 ** 4}


def _kind(cmd: str) -> str:
    word = cmd.split()[0].rsplit("/", 1)[-1] if cmd.split() else ""
    return {"top": "top", "free": "free", "df": "df"}.get(word, word)


def split_commands(text: str, keep: tuple[str, ...] | None = ("top", "free", "df")) -> tuple[str, dict[str, str]]:
    """(호스트, {top|free|df: 출력}). 프롬프트가 없으면 내용으로 짐작. keep=None 이면 모든 명령(첫 단어 기준)."""
    host, current = "", ""
    parts: dict[str, list[str]] = {}
    for line in text.replace("\r", "").splitlines():
        if line.lstrip().startswith("#") and not _PROMPT.match(line):
            continue  # 가상 샘플 표시 등
        m = _PROMPT.match(line)
        if m:
            host = host or m.group(1)
            if m.group(2):
                current = _kind(m.group(2))
                parts.setdefault(current, [])
            continue
        parts.setdefault(current, []).append(line)
    out = {k: "\n".join(v) for k, v in parts.items()}
    loose = out.pop("", "")
    for key, probe in (("top", lambda t: any(_CPU.match(x.strip()) for x in t.splitlines())),
                       ("free", lambda t: any(_MEM.match(x) for x in t.splitlines())),
                       ("df", lambda t: any(_DF_HEAD.match(x) for x in t.splitlines()))):
        if key not in out and probe(loose):
            out[key] = loose
    return host, {k: v for k, v in out.items() if keep is None or k in keep}


def looks_like(text: str) -> bool:
    _, cmds = split_commands(text)
    return parse_top(cmds.get("top", "")) is not None or parse_free(cmds.get("free", "")) is not None \
        or bool(parse_df(cmds.get("df", "")))


def parse_top(text: str) -> dict | None:
    """{'idle': 96.4, 'busy': 3.6}. Cpu 줄이 여러 개(CPU 별)면 첫 줄(전체)만."""
    for line in text.splitlines():
        m = _CPU.match(line.strip())
        if m:
            fields = {k: float(v) for v, k in _CPU_FIELD.findall(m.group(1))}
            if "id" in fields:
                return {"idle": fields["id"], "busy": round(100 - fields["id"], 1)}
    return None


def to_bytes(size: str) -> float | None:
    m = re.fullmatch(r"([\d.]+)\s*([KMGT]i?|B)?", size.strip(), re.I)
    if not m:
        return None
    return float(m.group(1)) * _UNIT[(m.group(2) or "").upper()]


def parse_free(text: str) -> dict | None:
    """{'total','used','available'(없으면 ''), 'ratio'} — ratio 는 available 이 있으면 (total-available)/total."""
    for line in text.splitlines():
        m = _MEM.match(line)
        if not m:
            continue
        total, used = m.group(1), m.group(2)
        avail = m.group(6) or ""
        t, u, a = to_bytes(total), to_bytes(used), to_bytes(avail) if avail else None
        ratio = None
        if t:
            ratio = (t - a) / t if a is not None else (u / t if u is not None else None)
        return {"total": total, "used": used, "available": avail, "ratio": ratio}
    return None


def parse_df(text: str) -> list[dict]:
    """[{'fs','size','used','avail','use','mount'}] (가상 파일시스템 제외)."""
    rows, seen_head = [], False
    pending = ""
    for line in text.splitlines():
        if _DF_HEAD.match(line):
            seen_head = True
            continue
        if not seen_head or not line.strip():
            continue
        if pending:  # 장치 이름이 길어 다음 줄로 넘어간 경우
            line, pending = pending + " " + line.strip(), ""
        m = _DF_ROW.match(line)
        if not m:
            if len(line.split()) == 1:
                pending = line.strip()
            continue
        fs, size, used, avail, use, mount = m.groups()
        if fs in _PSEUDO_FS or fs.startswith("/dev/loop"):
            continue
        rows.append({"fs": fs, "size": size, "used": used, "avail": avail, "use": int(use), "mount": mount})
    return rows


def unread_df(text: str) -> bool:
    """머리글 뒤에 사용률 형식으로 읽히지 않은 줄이 있는지."""
    lines = text.splitlines()
    head = next((i for i, line in enumerate(lines) if _DF_HEAD.match(line)), len(lines))
    return any("%" in line and not re.search(r"\s\d+%\s+/\S*\s*$", line) for line in lines[head + 1:])


def item_summary(text: str):
    """정기점검 항목 한 줄 (cm_sat.summary.ItemSummary)."""
    from ..cm_sat.summary import CHECK, OK, ItemSummary

    host, cmds = split_commands(text)
    parts, problems = [], []
    cpu = parse_top(cmds.get("top", ""))
    if cpu:
        parts.append(f"CPU 사용 {cpu['busy']:g}% (IDLE {cpu['idle']:g}%)")
        if cpu["busy"] >= CPU_WARN:
            problems.append(f"CPU 사용 {cpu['busy']:g}%")
    mem = parse_free(cmds.get("free", ""))
    if mem:
        parts.append(f"메모리 {mem['used']}/{mem['total']}")
        if mem["ratio"] is not None and mem["ratio"] >= MEM_WARN:
            problems.append(f"메모리 사용 {mem['ratio']:.0%}")
    disks = parse_df(cmds.get("df", ""))
    if disks:
        parts.append("디스크 " + ", ".join(f"{d['mount']} {d['use']}%" for d in disks))
        problems += [f"디스크 {d['mount']} {d['use']}%" for d in disks if d["use"] >= DISK_WARN]
    used = [c for c in ("top", "free", "df") if c in cmds]
    if "top" in used and not cpu:
        problems.append("top 결과를 읽지 못함")
    if "free" in used and (not mem or mem["ratio"] is None):
        problems.append("free 결과를 읽지 못함")
    if "df" in used and (not disks or unread_df(cmds["df"])):
        problems.append("df 결과 일부를 읽지 못함" if disks else "df 결과를 읽지 못함")
    label = f"서버 자원 ({host})" if host else "서버 자원"
    detail = ", ".join(parts)
    from .checks import summaries  # 녹취 서버: 재기동·DB·포트 요약도 상세에 (판정은 안 함)
    info = summaries(split_commands(text, keep=None)[1])
    if info:
        detail += " / " + "; ".join(info.values())
    if problems:
        return ItemSummary("/".join(used), label, CHECK, len(used), len(problems), detail + " — " + ", ".join(problems))
    return ItemSummary("/".join(used), label, OK, len(used), 0, detail)
