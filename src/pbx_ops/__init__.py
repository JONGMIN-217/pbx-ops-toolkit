"""pbx-ops-toolkit: 교환기 점검·장애 대응 도구 모음."""

__version__ = "0.1.0"  # 앞 두 자리만 쓴다. exe 는 빌드할 때마다 0.1.<빌드 번호> 가 된다
BUILD = "개발용"

try:  # packaging/write_build_info.py 가 exe 빌드 직전에 만든다 (레포에는 없음)
    from ._build import BUILD, VERSION as __version__  # type: ignore  # noqa: F401
except ImportError:
    pass


def version_label() -> str:
    """'0.1.147 (2026-12-28 11:40, 3ccc741)'"""
    return f"{__version__} ({BUILD})"
