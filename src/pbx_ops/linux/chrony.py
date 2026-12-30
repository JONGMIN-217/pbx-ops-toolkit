"""`chronyc sources -v` 출력 읽기: NTP 동기화 상태 (점검내역 'NTP Sync Status' 행).

chrony 공식 문서(chronyc 매뉴얼, sources)의 형식 기준. CM 셸·파일 서버 실출력으로 확인(2026-12-29).
  MS Name/IP address         Stratum Poll Reach LastRx Last sample
  ===============================================================================
  ^* ntp1.example.net              2   6   377    23   -923us[ -924us] +/-   43ms
M: ^ 서버, = 피어, # 직접 연결 시계
S: * 지금 동기화 중, + 함께 사용, - 사용 가능, x 시각이 다른 서버와 다름, ~ 변동 큼, ? 사용 불가(응답 없음 등)

판정: '*' 소스가 있고 응답(Reach)이 0 이 아니면 OK. 아니면 확인필요. 나머지 소스의 x·~·? 는 요약에 참고로만 적는다.
한 파일에 같은 서버의 출력이 여러 번 있으면(-v 다음 -y 등) 모두 OK 여야 OK, 요약은 마지막 출력.
프롬프트의 서버 이름이 둘 이상이면 어느 서버 결과인지 정할 수 없어 확인필요.
"""

from __future__ import annotations

import re
from collections import Counter

COMMAND = "chronyc sources"

_HEADER = re.compile(r"^\s*MS\s+Name/IP address\s+Stratum\s+Poll\s+Reach", re.I | re.M)
_ROW = re.compile(r"^\s*(?P<mode>[\^=#])(?P<state>[*+\-x~?])\s+(?P<name>\S+)\s+(?P<stratum>\d+)\s+(?P<poll>-?\d+)\s+"
                  r"(?P<reach>[0-7]{1,3})\s+(?P<last>\S+)\s+(?P<sample>\S.*?)\s*$")
_ROW_START = re.compile(r"^\s*[\^=#][*+\-x~?]\s+\S", re.M)
_COUNT = re.compile(r"^\s*210 Number of sources = (\d+)", re.M)
_NO_DAEMON = re.compile(r"^\s*506 Cannot talk to daemon", re.I | re.M)
_PROMPT = re.compile(r"^\s*\[?[\w.-]+@(?P<host>[\w.-]+)[^\n>#$]*[>#$]", re.M)
_FILE_SERVER = re.compile(r"file[\s_-]*server|파일[\s_-]*서버", re.I)
_NOTES = {"?": "사용 불가", "x": "시각 불일치", "~": "변동 큼"}


def parse(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        if m := _ROW.match(line):
            r = m.groupdict()
            rows.append({"mode": r["mode"], "state": r["state"], "name": r["name"], "stratum": int(r["stratum"]),
                         "reach": int(r["reach"], 8), "sample": " ".join(r["sample"].split())})
    return rows


def looks_like(text: str) -> bool:
    """머리글이 있고, 소스 줄을 모두 읽을 수 있는 출력. 형식이 다르면 판정하지 않는다."""
    if _NO_DAEMON.search(text):
        return True
    return bool(_HEADER.search(text)) and len(_ROW_START.findall(text)) == len(parse(text))


def is_file_server(label: str) -> bool:
    """파일 이름이나 양식 항목 글자가 파일 서버를 가리키는지."""
    return bool(_FILE_SERVER.search(label))


def _tables(text: str) -> list[str]:
    """머리글마다 나눈 출력. 머리글이 없으면 전체를 하나로 본다."""
    starts = [m.start() for m in _HEADER.finditer(text)]
    return [text[s:e] for s, e in zip(starts, starts[1:] + [len(text)])] or [text]


def judge(text: str) -> tuple[bool, str]:
    """(동기화 여부, 한 줄 요약)."""
    if _NO_DAEMON.search(text):
        return False, "chronyd 가 응답하지 않음 (506 Cannot talk to daemon)"
    hosts = list(dict.fromkeys(m["host"] for m in _PROMPT.finditer(text)))
    if len(hosts) > 1:
        return False, f"서버 {len(hosts)}대의 출력이 섞여 있음 ({', '.join(hosts)}). 서버마다 파일을 나눠 저장"
    tables = [parse(t) for t in _tables(text)]
    told = [int(n) for n in _COUNT.findall(text)]  # chronyc 가 알려 준 개수 (구버전만 나옴)
    if len(told) == len(tables) and (bad := next(((n, len(t)) for n, t in zip(told, tables) if n != len(t)), None)):
        return False, f"NTP 서버 {bad[0]}개 중 {bad[1]}개만 읽음, 원문 확인"
    results = [_judge_rows(t) for t in tables]
    return next((r for r in results if not r[0]), results[-1])


def _judge_rows(rows: list[dict]) -> tuple[bool, str]:
    if not rows:
        return False, "chronyc 목록에 NTP 서버가 없음 (서버에 NTP 설정이 있는지 확인)"
    selected = next((r for r in rows if r["state"] == "*"), None)
    counts = Counter(_NOTES[r["state"]] for r in rows if r["state"] in _NOTES)
    notes = "".join(f", {k} {v}개" for k, v in counts.items())
    total = f"NTP 서버 {len(rows)}개{notes}"
    if selected is None:
        return False, f"동기화된 NTP 서버 없음 ({total})"
    if selected["reach"] == 0:
        return False, f"{selected['name']} 최근 응답 없음 (Reach 0, {total})"
    return True, f"{selected['name']} 와 동기화 (Stratum {selected['stratum']}, {selected['sample']}, {total})"


def item_summary(text: str, name: str = ""):
    from ..cm_sat.summary import CHECK, OK, ItemSummary

    ok, detail = judge(text)
    item = "NTP 동기화 (파일 서버)" if is_file_server(name) else "NTP 동기화"
    return ItemSummary(COMMAND, item, OK if ok else CHECK, len(parse(_tables(text)[-1])), 0 if ok else 1, detail)
