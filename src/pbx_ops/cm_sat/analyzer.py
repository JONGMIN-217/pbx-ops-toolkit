"""분석 진입점: 텍스트 -> 구간 분리 -> 파싱 -> 판정."""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Finding, ParseResult
from .parsers import PARSERS
from .preprocess import split_sections
from .rules import (
    RuleOptions,
    alarm_summary,
    check_alarms,
    check_registered,
    check_stations,
    check_trunks,
    check_unregistered,
)


@dataclass
class AnalysisResult:
    findings: list[Finding] = field(default_factory=list)
    parsed: dict[str, ParseResult] = field(default_factory=dict)  # 명령 키 -> 결과 (같은 명령은 합침)
    notes: list[str] = field(default_factory=list)  # 사용자에게 알릴 참고 사항

    def summary(self) -> dict[str, int]:
        """명령별 파싱한 레코드 수."""
        return {cmd: len(p.records) for cmd, p in self.parsed.items()}


def analyze_text(text: str, forced_command: str | None = None, opts: RuleOptions | None = None) -> AnalysisResult:
    opts = opts or RuleOptions()
    result = AnalysisResult()

    for sec in split_sections(text, forced_command):
        parser = PARSERS.get(sec.command)
        if parser is None:
            result.notes.append(f"지원하지 않는 명령: {sec.command}")
            continue
        pr = parser(sec.lines)
        merged = result.parsed.setdefault(sec.command, ParseResult(command=sec.command))
        merged.records.extend(pr.records)
        merged.unparsed.extend(pr.unparsed)

    if not result.parsed:
        result.notes.append("인식한 명령 출력이 없습니다. 명령 줄 또는 화면 제목까지 함께 붙여 넣거나 --type 을 지정하세요.")
        return result

    p = result.parsed
    if "list station" in p:
        result.findings += check_stations(p["list station"].records)
    if "status trunk" in p:
        result.findings += check_trunks(p["status trunk"].records)
    if "display alarms" in p:
        ext_names = {r["ext"]: r["name"] for r in p["list station"].records} if "list station" in p else {}
        result.findings += check_alarms(p["display alarms"].records, ext_names, opts.all_alarms)
        summary = alarm_summary(p["display alarms"].records)
        if summary:
            result.notes.append(f"미해결 알람 MO별: {summary}")
            if not opts.all_alarms and any(r["active"] and r["type"] != "MAJOR" for r in p["display alarms"].records):
                result.notes.append("MINOR/WARNING 알람은 표에서 뺐습니다. 전체를 보려면 --all-alarms")
    if "list registered-ip-stations" in p:
        result.findings += check_registered(p["list registered-ip-stations"].records, opts)
    if "list station" in p and "list registered-ip-stations" in p:
        result.findings += check_unregistered(p["list station"].records, p["list registered-ip-stations"].records)
    elif "list station" in p or "list registered-ip-stations" in p:
        result.notes.append("list station 과 list registered-ip-stations 를 함께 넣으면 미등록 IP 단말까지 교차 점검합니다.")

    for cmd, pr in p.items():
        if pr.unparsed:
            result.notes.append(f"{cmd}: 해석하지 못한 줄 {len(pr.unparsed)}개 (형식 확인 필요)")

    result.findings.sort(key=lambda f: -int(f.severity))
    return result
