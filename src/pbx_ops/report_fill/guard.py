"""양식 보호: 입력 가능한 칸 밖은 한 글자도 바뀌지 않게.

1) 쓰기 전: 바꿀 칸이 모두 입력 가능한 칸 목록(fields.scan)에 있는지 확인 → 없으면 그 칸은 버림
2) 쓴 뒤  : 결과 파일을 양식과 비교. 시트 XML 이 아닌 파일은 바이트가 같아야 하고,
            시트 XML 은 입력 가능한 칸을 지운 나머지가 같아야 한다 → 다르면 결과 파일을 지우고 오류
"""

from __future__ import annotations

import os
import re
import zipfile

from .xlsx import sheet_paths, write_copy


class TemplateChanged(Exception):
    """결과 파일에서 입력 가능한 칸 밖이 바뀜."""


def filter_updates(updates: dict[str, dict], allowed: dict[str, set[str]]) -> tuple[dict[str, dict], list[str]]:
    """시트 이름 → {칸: 값} 중 허용된 칸만. (남은 것, 버린 칸 설명)."""
    kept: dict[str, dict] = {}
    dropped: list[str] = []
    for sheet, vals in updates.items():
        ok = allowed.get(sheet, set())
        for coord, v in vals.items():
            if coord in ok:
                kept.setdefault(sheet, {})[coord] = v
            else:
                dropped.append(f"{sheet}!{coord}")
    return kept, dropped


def _strip(xml: str, coords: set[str]) -> str:
    xml = re.sub(r"<row([^>]*?)/>", r"<row\1></row>", xml)
    for coord in coords:
        xml = re.sub(r'<c r="%s"(?:[^>]*?/>|[^>]*?>.*?</c>)' % coord, "", xml, flags=re.S)
    return xml


def verify(template: str, out: str, allowed: dict[str, set[str]]) -> None:
    with zipfile.ZipFile(template) as a, zipfile.ZipFile(out) as b:
        by_path = {p: allowed.get(n, set()) for n, p in sheet_paths(a).items()}
        if sorted(a.namelist()) != sorted(b.namelist()):
            raise TemplateChanged("결과 파일의 구성 파일 목록이 양식과 다름")
        for name in a.namelist():
            da, db = a.read(name), b.read(name)
            if da == db:
                continue
            if name not in by_path:
                raise TemplateChanged(f"양식 부분이 바뀜: {name}")
            if _strip(da.decode("utf-8"), by_path[name]) != _strip(db.decode("utf-8"), by_path[name]):
                raise TemplateChanged(f"입력 칸 밖이 바뀜: {name}")


def guarded_write(template: str, out: str, updates: dict[str, dict], allowed: dict[str, set[str]]) -> list[str]:
    """허용된 칸만 써서 결과 파일을 만들고 검사. 버린 칸 목록을 돌려준다."""
    kept, dropped = filter_updates(updates, allowed)
    with zipfile.ZipFile(template) as z:
        paths = sheet_paths(z)
    by_path = {paths[s]: v for s, v in kept.items() if s in paths}
    first = next(iter(by_path), next(iter(paths.values())))
    write_copy(template, out, first, by_path.pop(first, {}), by_path or None)
    try:
        verify(template, out, allowed)
    except TemplateChanged:
        os.remove(out)
        raise
    return dropped
