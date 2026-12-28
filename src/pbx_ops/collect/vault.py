"""솔루션별 비밀번호·PIN 저장 (윈도우 암호화 DPAPI).

사이트 설정 파일 옆 <이름>.secrets 에 암호문만 쓴다. 저장한 PC 의 같은 윈도우 계정에서만 풀린다.
윈도우가 아니면 저장하지 않는다 (available() 이 False).
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
from pathlib import Path

Secrets = dict  # {Login.key: (비밀번호, PIN)}. PIN 은 CM 만
_UI_FORBIDDEN = 0x1


class VaultError(OSError):
    pass


def available() -> bool:
    return sys.platform == "win32"


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _dpapi(name: str, data: bytes) -> bytes:
    if not available():
        raise VaultError("윈도우에서만 저장할 수 있습니다")
    fn = getattr(ctypes.WinDLL("crypt32", use_last_error=True), name)
    ptr = ctypes.POINTER(_Blob)
    fn.argtypes = [ptr, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ptr]
    fn.restype = ctypes.c_int
    buf = ctypes.create_string_buffer(data, len(data))
    src, out = _Blob(len(data), ctypes.cast(buf, ctypes.c_void_p)), _Blob()
    if not fn(ctypes.byref(src), None, None, None, None, _UI_FORBIDDEN, ctypes.byref(out)):
        raise VaultError(f"윈도우 암호화 오류 {ctypes.get_last_error()}")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        free = ctypes.WinDLL("kernel32").LocalFree
        free.argtypes, free.restype = [ctypes.c_void_p], ctypes.c_void_p
        free(out.data)


def protect(data: bytes) -> bytes:
    return _dpapi("CryptProtectData", data)


def unprotect(data: bytes) -> bytes:
    return _dpapi("CryptUnprotectData", data)


def path_for(ini: str | Path) -> Path:
    return Path(ini).with_suffix(".secrets")


def save(ini: str | Path, secrets: Secrets) -> None:
    """빈칸뿐이면 저장된 파일을 지운다."""
    keep = {k: list(v) for k, v in secrets.items() if any(v)}
    path = path_for(ini)
    if not keep:
        path.unlink(missing_ok=True)
        return
    blob = protect(json.dumps(keep).encode("utf-8"))
    tmp = path.with_suffix(".secrets.tmp")
    tmp.write_bytes(blob)
    os.replace(tmp, path)


def load(ini: str | Path) -> Secrets:
    """저장한 것이 없으면 빈 dict. 다른 PC·윈도우 계정의 파일이면 VaultError."""
    path = path_for(ini)
    if not path.is_file():
        return {}
    try:
        return {k: (str(v[0]), str(v[1])) for k, v in json.loads(unprotect(path.read_bytes())).items()}
    except (ValueError, IndexError, AttributeError, TypeError) as e:
        raise VaultError("저장된 비밀번호 파일을 읽을 수 없습니다") from e


def delete(ini: str | Path) -> None:
    path_for(ini).unlink(missing_ok=True)
