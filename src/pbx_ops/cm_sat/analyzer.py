"""분석 진입점: 텍스트 -> 형식 판별 -> 파싱 -> 판정.

형식(screen / fields / export data)은 파일마다 따로 판별하므로 여러 파일은 analyze_texts 로 넘긴다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .formats import detect_format, parse_export_data, parse_fields
from .models import Finding, ParseResult
from .parsers import PARSERS, aesvcs, systime
from .preprocess import split_sections
from . import trunk_groups
from .rules import (
    RuleOptions,
    alarm_summary,
    check_aes_cti,
    check_aes_interface,
    check_aes_link,
    check_alarms,
    check_capacity,
    check_health,
    check_registered,
    check_save,
    check_registration_unknown,
    check_software,
    check_stations,
    check_time,
    check_media_gateways,
    check_occupancy,
    check_trunk_groups,
    check_trunks,
    check_unregistered, check_test_results)


ANALYZED_COMMANDS = ("list station", "status trunk", "display alarms", "list registered-ip-stations",
                     "list trunk-group", "status media-gateways", "display capacity", "status health",
                     "list configuration software", "list measurements occupancy summary", "test results",
                     *aesvcs.COMMANDS, systime.TIME, systime.SAVE)


@dataclass
class AnalysisResult:
    findings: list[Finding] = field(default_factory=list)
    parsed: dict[str, ParseResult] = field(default_factory=dict)  # 명령 키 -> 결과 (같은 명령은 합침)
    notes: list[str] = field(default_factory=list)  # 사용자에게 알릴 참고 사항
    formats: list[tuple[str, str, str]] = field(default_factory=list)  # (파일 이름, 형식, 명령)

    def summary(self) -> dict[str, int]:
        """명령별 파싱한 레코드 수."""
        return {cmd: len(p.records) for cmd, p in self.parsed.items()}


def _merge(result: "AnalysisResult", pr: ParseResult) -> None:
    merged = result.parsed.setdefault(pr.command, ParseResult(command=pr.command))
    merged.records.extend(pr.records)
    merged.unparsed.extend(pr.unparsed)
    merged.meta.update(pr.meta)  # 화면 위쪽 합계: 페이지마다 같은 값이 다시 나올 수 있어 더하지 않음


def parse_into(result: "AnalysisResult", text: str, name: str = "", forced_command: str | None = None) -> None:
    """텍스트 1개(파일 1개)를 형식에 맞게 파싱해 result.parsed 에 합친다."""
    fmt = detect_format(text)
    label = f"{name}: " if name else ""
    if fmt == "fields":
        pr = parse_fields(text, name, forced_command)
        if pr is None:
            result.notes.append(f"{label}export fields 형식인데 어떤 명령인지 알 수 없습니다 (--type 지정)")
            return
        result.formats.append((name, fmt, pr.command))
        _merge(result, pr)
        return
    if fmt == "export_data":
        pr = parse_export_data(text)
        if pr is None:
            result.notes.append(f"{label}export data 형식인데 지원하지 않는 항목입니다 (현재 station 만)")
            return
        result.formats.append((name, fmt, pr.command))
        _merge(result, pr)
        return
    for sec in split_sections(text, forced_command):
        parser = PARSERS.get(sec.command)
        if parser is None:
            result.notes.append(f"지원하지 않는 명령: {sec.command}")
            continue
        result.formats.append((name, fmt, sec.command))
        _merge(result, parser(sec.lines))


def analyze_texts(items: list[tuple[str, str]], forced_command: str | None = None,
                  opts: RuleOptions | None = None) -> AnalysisResult:
    """(이름, 텍스트) 여러 개를 각각 형식 판별·파싱한 뒤 한꺼번에 판정한다."""
    result = AnalysisResult()
    for name, text in items:
        parse_into(result, text, name, forced_command)
    return judge(result, opts or RuleOptions())


def analyze_text(text: str, forced_command: str | None = None, opts: RuleOptions | None = None) -> AnalysisResult:
    return analyze_texts([("", text)], forced_command, opts)


def judge(result: AnalysisResult, opts: RuleOptions) -> AnalysisResult:
    if not any(c in result.parsed for c in ANALYZED_COMMANDS):
        if not result.parsed:
            result.notes.append("인식한 명령 출력이 없습니다. 명령 줄 또는 화면 제목까지 함께 붙여 넣거나 --type 을 지정하세요.")
        return result

    p = result.parsed
    if "list station" in p:
        result.findings += check_stations(p["list station"].records)
    if "status trunk" in p:
        if "list trunk-group" in p:
            states = trunk_groups.combine(p["list trunk-group"].records, p["status trunk"].records)
            p["status trunk"].meta["groups"] = states
            if left := trunk_groups.coverage(states):
                result.notes.append(f"status trunk: {left}")
        result.findings += check_trunks(p["status trunk"].records, p["status trunk"].meta.get("groups", ()))
    if "display alarms" in p:
        ext_names = {r["ext"]: r["name"] for r in p["list station"].records} if "list station" in p else {}
        result.findings += check_alarms(p["display alarms"].records, ext_names, opts.all_alarms)
        summary = alarm_summary(p["display alarms"].records)
        if summary:
            result.notes.append(f"미해결 알람 MO별: {summary}")
            if not opts.all_alarms and any(r["active"] and r["type"] != "MAJOR" for r in p["display alarms"].records):
                result.notes.append("MINOR/WARNING 알람은 표에서 뺐습니다. 전체를 보려면 --all-alarms")
    if "list trunk-group" in p:
        result.findings += check_trunk_groups(p["list trunk-group"].records)
    if "status media-gateways" in p:
        result.findings += check_media_gateways(p["status media-gateways"].records, p["status media-gateways"].meta)
    if "display capacity" in p:
        result.findings += check_capacity(p["display capacity"].records)
    if "status health" in p:
        result.findings += check_health(p["status health"].records, p["status health"].meta)
    if "list configuration software" in p:
        result.findings += check_software(p["list configuration software"].records)
    if "list measurements occupancy summary" in p:
        result.findings += check_occupancy(p["list measurements occupancy summary"].records)
    if aesvcs.LINK in p:
        result.findings += check_aes_link(p[aesvcs.LINK].records,
                                          p[aesvcs.INTERFACE].records if aesvcs.INTERFACE in p else None,
                                          p[aesvcs.CTI].records if aesvcs.CTI in p else None)
    if aesvcs.CTI in p:
        result.findings += check_aes_cti(p[aesvcs.CTI].records)
    if aesvcs.INTERFACE in p:
        result.findings += check_aes_interface(p[aesvcs.INTERFACE].records)
    if systime.TIME in p:
        result.findings += check_time(p[systime.TIME].records)
    if systime.SAVE in p:
        result.findings += check_save(p[systime.SAVE].records)
    if "test results" in p:
        result.findings += check_test_results(p["test results"].records)
    if "list registered-ip-stations" in p:
        result.findings += check_registered(p["list registered-ip-stations"].records, opts)
    if "list station" in p and "list registered-ip-stations" in p:
        result.findings += check_unregistered(p["list station"].records, p["list registered-ip-stations"].records)
    elif "list station" in p or "list registered-ip-stations" in p:
        result.notes.append("list station 과 list registered-ip-stations 를 함께 넣으면 미등록 IP 단말까지 교차 점검합니다.")

        if "list station" in p:
            result.findings += check_registration_unknown(p["list station"].records)

    for cmd, pr in p.items():
        if pr.unparsed:
            result.notes.append(f"{cmd}: 해석하지 못한 줄 {len(pr.unparsed)}개 (형식 확인 필요)")

    result.findings.sort(key=lambda f: -int(f.severity))
    return result
