"""exe 빌드 직전에 버전을 기록한다.

  python packaging/write_build_info.py <빌드 번호> <커밋>

src/pbx_ops/_build.py        프로그램이 읽는 버전 (창 제목, --version, 수집 기록)
build/version_<exe 이름>.txt  exe 파일 속성(우클릭 → 속성 → 자세히)에 넣을 정보
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXES = {"pbx-ops": "PBX 점검 도구 (명령 버전)", "pbx-ops-gui": "PBX 점검 도구"}


def build_info(number: int, commit: str, now: datetime, base: str) -> tuple[str, str]:
    """(버전, 빌드 설명). 시각은 한국 시간."""
    kst = now.astimezone(timezone(timedelta(hours=9)))
    return f"{'.'.join(base.split('.')[:2])}.{number}", f"{kst:%Y-%m-%d %H:%M}, {commit[:7]}"


def file_properties(name: str, title: str, version: str, build: str) -> str:
    nums = tuple(int(n) for n in version.split(".")) + (0,)
    strings = {"FileDescription": title, "FileVersion": f"{version} ({build})", "InternalName": name,
               "OriginalFilename": f"{name}.exe", "ProductName": "pbx-ops-toolkit", "ProductVersion": version}
    rows = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in strings.items())
    return (f"VSVersionInfo(ffi=FixedFileInfo(filevers={nums}, prodvers={nums}), kids=["
            f"StringFileInfo([StringTable('041204B0', [{rows}])]), "
            "VarFileInfo([VarStruct('Translation', [1042, 1200])])])\n")


def main(number: str, commit: str) -> None:
    init = (ROOT / "src/pbx_ops/__init__.py").read_text(encoding="utf-8")
    base = re.search(r'__version__ = "([\d.]+)"', init)[1]
    version, build = build_info(int(number), commit, datetime.now(timezone.utc), base)
    (ROOT / "src/pbx_ops/_build.py").write_text(f"VERSION = {version!r}\nBUILD = {build!r}\n", encoding="utf-8")
    out = ROOT / "build"
    out.mkdir(exist_ok=True)
    for name, title in EXES.items():
        (out / f"version_{name}.txt").write_text(file_properties(name, title, version, build), encoding="utf-8")
    print(version)


if __name__ == "__main__":
    main(*sys.argv[1:])
