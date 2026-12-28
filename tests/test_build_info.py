"""exe 빌드 버전 기록."""

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "packaging" / "write_build_info.py"


def test_version_and_file_properties():
    spec = importlib.util.spec_from_file_location("write_build_info", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    version, build = m.build_info(147, "3ccc74123f", datetime(2026, 12, 28, 2, 40, tzinfo=timezone.utc), "0.1.0")
    assert (version, build) == ("0.1.147", "2026-12-28 11:40, 3ccc741")
    text = m.file_properties("pbx-ops-gui", "PBX 점검 도구", version, build)
    compile(text, "version", "eval")
    assert "filevers=(0, 1, 147, 0)" in text and "'ProductVersion', '0.1.147'" in text
