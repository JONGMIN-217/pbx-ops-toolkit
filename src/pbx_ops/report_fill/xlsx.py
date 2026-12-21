"""xlsx 를 XML 수준에서 최소 수정한다.

openpyxl 로 열고 저장하면 양식의 그림(wmf 로고 등)·일부 서식이 사라질 수 있다.
그래서 대상 시트 XML 의 지정 셀만 바꾸고, 나머지 파일은 바이트 그대로 복사한다.
표준 라이브러리만 사용.
"""

from __future__ import annotations

import posixpath
import re
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
_COORD = re.compile(r"^([A-Z]+)(\d+)$")


def col_index(col: str) -> int:
    n = 0
    for ch in col:
        n = n * 26 + (ord(ch) - 64)
    return n


def split_coord(coord: str) -> tuple[str, int]:
    m = _COORD.match(coord)
    if not m:
        raise ValueError(f"셀 주소 형식 오류: {coord}")
    return m.group(1), int(m.group(2))


def sheet_paths(z: zipfile.ZipFile) -> dict[str, str]:
    """시트 이름 → zip 안 경로 (xl/worksheets/sheetN.xml)."""
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    target = {r.get("Id"): r.get("Target") for r in rels.findall("rel:Relationship", NS)}
    out = {}
    for s in wb.find("m:sheets", NS):
        rid = s.get(f"{{{NS['r']}}}id")
        t = target[rid]
        path = t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join("xl", t))
        out[s.get("name")] = path
    return out


def shared_string_xml(z: zipfile.ZipFile) -> list[str]:
    """sharedStrings 의 <si> 안쪽 XML 그대로 (서식 run 유지용)."""
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    data = z.read("xl/sharedStrings.xml").decode("utf-8")
    return re.findall(r"<si>(.*?)</si>", data, re.S)


def shared_strings(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")) for si in root.findall("m:si", NS)]


def read_cells(z: zipfile.ZipFile, sheet_path: str) -> dict[str, str]:
    """시트의 셀 값(문자열) 읽기. 값 없는 셀은 제외."""
    sst = shared_strings(z)
    root = ET.fromstring(z.read(sheet_path))
    out = {}
    for c in root.iter(f"{{{NS['m']}}}c"):
        t = c.get("t")
        if t == "inlineStr":
            val = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
        else:
            v = c.find("m:v", NS)
            if v is None or v.text is None:
                continue
            val = sst[int(v.text)] if t == "s" else v.text
        if val != "":
            out[c.get("r")] = val
    return out


class Rich(str):
    """서식 있는 글자(run) XML 조각 그대로 쓰기. 예) Wingdings 체크박스 글자가 섞인 칸."""


def _cell_xml(coord: str, text, style: str | None) -> str:
    s_attr = f' s="{style}"' if style else ""
    if isinstance(text, Rich):
        return f'<c r="{coord}"{s_attr} t="inlineStr"><is>{text}</is></c>'
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return f'<c r="{coord}"{s_attr}><v>{text}</v></c>'  # 숫자(날짜 일련번호 등): 셀 서식으로 표시
    return f'<c r="{coord}"{s_attr} t="inlineStr"><is><t xml:space="preserve">{escape(text)}</t></is></c>'


def set_cells(xml: str, values: dict) -> str:
    """시트 XML 문자열에서 지정 셀을 값으로 바꾼다. 셀 서식(s)은 유지.

    값이 str 이면 글자, int/float 이면 숫자(날짜 칸은 엑셀 일련번호)로 쓴다."""
    for coord, text in values.items():
        col, row = split_coord(coord)
        cell_re = re.compile(r'<c r="%s"(?P<attrs>[^>]*?)(?:/>|>.*?</c>)' % coord, re.S)
        m = cell_re.search(xml)
        if m:
            sm = re.search(r'\ss="(\d+)"', m.group("attrs"))
            xml = xml[: m.start()] + _cell_xml(coord, text, sm.group(1) if sm else None) + xml[m.end():]
            continue
        row_re = re.compile(r'<row r="%d"(?P<attrs>[^>]*?)(?:/>|>(?P<body>.*?)</row>)' % row, re.S)
        rm = row_re.search(xml)
        new_cell = _cell_xml(coord, text, None)
        if rm is None:
            raise ValueError(f"{coord}: 행 {row} 이 시트에 없습니다 (양식 구조 확인)")
        body = rm.group("body") or ""
        # 열 순서에 맞게 끼워 넣기
        cells = list(re.finditer(r'<c r="([A-Z]+)\d+"', body))
        pos = len(body)
        for cm in cells:
            if col_index(cm.group(1)) > col_index(col):
                pos = cm.start()
                break
        body = body[:pos] + new_cell + body[pos:]
        attrs = rm.group("attrs")
        xml = xml[: rm.start()] + f'<row r="{row}"{attrs}>{body}</row>' + xml[rm.end():]
    return xml


def write_copy(template: str, out: str, sheet_path: str, values: dict,
               more: dict[str, dict] | None = None) -> None:
    """양식을 복사하면서 지정 셀만 바꾼다. more: 다른 시트 경로 → 셀 값 (표지 날짜 등)."""
    by_path = dict(more or {})
    by_path[sheet_path] = {**by_path.get(sheet_path, {}), **values}
    with zipfile.ZipFile(template) as zin, zipfile.ZipFile(out, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if by_path.get(info.filename):
                data = set_cells(data.decode("utf-8"), by_path[info.filename]).encode("utf-8")
            zout.writestr(info, data)


def read_raw_cells(z: zipfile.ZipFile, sheet_path: str) -> dict[str, tuple[str | None, str]]:
    """셀 주소 → (t 속성, 원래 값 글자). 빈 셀은 값이 ''. 값 종류(숫자/글자)를 알아야 할 때."""
    root = ET.fromstring(z.read(sheet_path))
    out = {}
    for c in root.iter(f"{{{NS['m']}}}c"):
        v = c.find("m:v", NS)
        out[c.get("r")] = (c.get("t"), v.text if v is not None and v.text else "")
    return out
