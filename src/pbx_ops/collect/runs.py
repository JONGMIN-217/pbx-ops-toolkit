"""저장된 수집 결과 폴더(<저장 폴더>/<사이트>/<날짜_시각>/) 읽기."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class Run:
    folder: Path
    site: str
    when: datetime
    files: list[str] = field(default_factory=list)  # 성공한 명령의 결과 파일
    failures: list[tuple[str, str, str]] = field(default_factory=list)  # (어디, 명령, 이유)
    stopped: bool = False
    version: str = ""  # 수집한 프로그램 버전 (예: 0.1.147)
    commands: list[dict] = field(default_factory=list)  # manifest 의 명령 기록 그대로


def load(folder: str | Path) -> Run | None:
    """manifest.json 이 없거나 읽을 수 없으면 None."""
    folder = Path(folder)
    try:
        d = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        run = Run(folder, d["site"], datetime.fromisoformat(d["collected_at"]), stopped=bool(d.get("stopped")),
                  version=str(d.get("tool", "")).removeprefix("pbx-ops ").strip(), commands=d["commands"])
        for c in d["commands"]:
            if c["ok"]:
                run.files += [str(folder / f) for f in c["files"]
                              if f.endswith(".txt") and not f.endswith(".ossi.txt") and (folder / f).is_file()]
            else:
                run.failures.append((c.get("device") or "CM", c["command"], c["error"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return run


def latest(out_root: str | Path, site: str) -> Run | None:
    """이 사이트의 가장 최근 수집. 중지했거나 하나도 못 받은 수집은 건너뛴다."""
    base = Path(out_root) / site
    if not base.is_dir():
        return None
    runs = (load(p) for p in sorted((p for p in base.iterdir() if p.is_dir()), reverse=True))
    return next((r for r in runs if r and r.site == site and r.files and not r.stopped), None)


def group_failures(failures: list[tuple[str, str, str]]) -> list[tuple[str, list[str], str]]:
    """같은 곳에서 같은 이유로 실패한 명령을 한 줄로: (어디, 명령들, 이유)."""
    out: dict[tuple[str, str], list[str]] = {}
    for where, command, error in failures:
        out.setdefault((where, error), []).append(command)
    return [(where, cmds, error) for (where, error), cmds in out.items()]


def failure_lines(failures: list[tuple[str, str, str]]) -> list[str]:
    lines = []
    for where, cmds, error in group_failures(failures):
        what = cmds[0] if len(cmds) == 1 else f"명령 {len(cmds)}개"
        lines.append(f"실패 [{where}] {what}: {error}")
    return lines
