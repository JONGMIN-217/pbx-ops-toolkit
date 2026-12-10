"""공통 파일 읽기: UTF-8(BOM 포함) 우선, 안 되면 CP949(윈도우 한글 기본)로."""

from __future__ import annotations

from pathlib import Path


def read_text_any(path: str | Path) -> str:
    data = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp949"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")
