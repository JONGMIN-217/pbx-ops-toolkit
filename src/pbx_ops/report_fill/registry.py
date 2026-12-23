"""사이트별 점검 문서 양식 등록.

점검 PC 사용자 폴더에만 저장한다 (사이트 설정과 같은 곳):
  윈도우: %APPDATA%\\pbx-ops\\templates\\<사이트>\\template.xlsx + meta.json
등록한 양식은 읽기 전용으로 두고 지문(SHA-256)을 남긴다. 쓸 때마다 지문을 다시 확인해
바뀐 양식(누가 고쳤거나 손상)은 쓰지 않는다. 결과는 항상 새 파일로 만든다.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import fields as fieldmod

_NAME = re.compile(r"^[\w가-힣][\w가-힣 .-]{0,40}$")


class RegistryError(Exception):
    pass


def default_dir() -> Path:
    base = os.environ.get("APPDATA")
    return (Path(base) / "pbx-ops" / "templates") if base else (Path.home() / ".pbx-ops" / "templates")


def sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Registered:
    site: str
    path: Path
    sha256: str
    original_name: str
    registered_at: str
    field_count: int


class TemplateStore:
    def __init__(self, root: str | Path | None = None):
        self.root = Path(root) if root else default_dir()

    def _dir(self, site: str) -> Path:
        if not _NAME.match(site or ""):
            raise RegistryError(f"사이트 이름에 쓸 수 없는 글자가 있습니다: {site!r}")
        return self.root / site

    def register(self, site: str, xlsx: str | Path, replace: bool = False) -> Registered:
        src = Path(xlsx)
        try:
            with zipfile.ZipFile(src) as z:
                if "xl/workbook.xml" not in z.namelist():
                    raise RegistryError("엑셀(xlsx) 파일이 아닙니다")
        except (OSError, zipfile.BadZipFile) as e:
            raise RegistryError(f"양식 파일을 열 수 없습니다: {e}") from e
        found = fieldmod.scan(str(src))
        if not found:
            raise RegistryError("입력할 칸을 찾지 못했습니다 (점검내역 Status 열·CTI/녹취 Master 열 확인)")
        d = self._dir(site)
        if (d / "meta.json").exists():
            if not replace:
                raise RegistryError(f"'{site}' 에 이미 등록한 양식이 있습니다 (바꾸려면 교체)")
            self.remove(site)
        d.mkdir(parents=True, exist_ok=True)
        dst = d / "template.xlsx"
        shutil.copyfile(src, dst)
        os.chmod(dst, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
        meta = {"site": site, "sha256": sha256(dst), "original_name": src.name,
                "registered_at": datetime.now().isoformat(timespec="seconds"), "field_count": len(found)}
        (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.get(site)

    def get(self, site: str) -> Registered:
        d = self._dir(site)
        try:
            meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise RegistryError(f"'{site}' 에 등록한 양식이 없습니다") from e
        return Registered(site, d / "template.xlsx", meta["sha256"], meta.get("original_name", ""),
                          meta.get("registered_at", ""), meta.get("field_count", 0))

    def list(self) -> list[Registered]:
        if not self.root.is_dir():
            return []
        out = []
        for d in sorted(self.root.iterdir()):
            if (d / "meta.json").exists():
                try:
                    out.append(self.get(d.name))
                except RegistryError:
                    continue
        return out

    def checked_path(self, site: str) -> Path:
        """지문이 등록 때와 같은지 확인한 양식 경로."""
        reg = self.get(site)
        if not reg.path.exists():
            raise RegistryError(f"'{site}' 양식 파일이 없습니다. 다시 등록해 주세요")
        if sha256(reg.path) != reg.sha256:
            raise RegistryError(f"'{site}' 양식이 등록 뒤에 바뀌었습니다. 쓰지 않습니다 (다시 등록해 주세요)")
        return reg.path

    def has(self, site: str) -> bool:
        try:
            return (self._dir(site) / "meta.json").exists()
        except RegistryError:
            return False

    def rename(self, old: str, new: str) -> None:
        """사이트 이름이 바뀌면 등록 양식도 옮긴다 (지문 확인 후 새 이름으로 다시 등록)."""
        if old == new or not self.has(old):
            return
        src = self.checked_path(old)
        original = self.get(old).original_name
        reg = self.register(new, src, replace=True)
        meta_path = self._dir(new) / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["original_name"] = original
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        self.remove(old)
        return reg

    def remove(self, site: str) -> None:
        d = self._dir(site)
        for p in d.glob("*"):
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
            p.unlink()
        if d.exists():
            d.rmdir()
