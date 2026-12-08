from pathlib import Path

import pytest

SAMPLES = Path(__file__).resolve().parent.parent / "samples" / "cm_sat" / "virtual"


@pytest.fixture
def sample():
    def _load(name: str) -> str:
        return (SAMPLES / name).read_text(encoding="utf-8")

    return _load
