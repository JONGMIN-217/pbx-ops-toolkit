"""수집 실행: 명령 실행 → out/<사이트>/<YYYYMMDD_HHMM>/ 저장 + manifest.json.

결과 파일은 점검 PC 안에만 남는다 (외부 전송 없음).
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Callable

from .. import __version__
from ..cm_sat.parsers import systime
from . import ossi
from .config import SiteConfig
from .sat import SatSession
from .sunt import SuntSession
from . import certs, gateways, runs, safety, shell, trunks
from ..cm_shell import duplex
from .devices import CM_LOGIN, GATEWAY_LOGIN, PROFILES, STANDBY, Device
from .transport import CollectError, Stopped, Transport


def file_stem(command: str) -> str:
    """'display holiday-table 1' → 'display_holiday_table_1'."""
    return re.sub(r"[^A-Za-z0-9]+", "_", command.strip()).strip("_").lower() or "output"


def fields_header(when: datetime) -> str:
    # ASA export fields 첫 줄과 같은 모양 (시스템 이름은 남기지 않음)
    h = when.strftime("%I:%M %p").lstrip("0")
    return f"{when.month}-{when.day}-{when.year}  {h}  -  Report for Voice System name:"


@dataclass
class CommandResult:
    kind: str  # sat | shell | device
    command: str
    ok: bool
    files: list[str] = field(default_factory=list)
    records: int = 0
    error: str = ""
    device: str = ""  # CM 외 장비 (예: 'G450 g450-1'). CM 이면 빈칸
    login: str = CM_LOGIN  # 어느 솔루션의 결과인지 (devices.Login.key)
    carried: bool = False  # 이번에 고르지 않아 앞 수집에서 가져온 결과


@dataclass
class CollectResult:
    out_dir: Path
    results: list[CommandResult] = field(default_factory=list)
    when: datetime | None = None
    certs: list = field(default_factory=list)  # certs.CertDate (인증서 만료일)
    stopped: bool = False  # 사용자가 중지함

    def sat_texts(self) -> list[Path]:
        """분석기에 넣을 SAT 결과 파일 (화면/fields 텍스트, 원문 로그 제외)."""
        return [self.out_dir / f for r in self.results if r.kind == "sat" and r.ok
                for f in r.files if f.endswith(".txt") and not f.endswith(".ossi.txt")]

    def device_texts(self) -> list[Path]:
        """CM 외 장비의 결과 파일."""
        return [self.out_dir / f for r in self.results if r.kind == "device" and r.ok for f in r.files]

    def failure_lines(self) -> list[str]:
        return runs.failure_lines([(r.device or f"CM {r.kind}", r.command, r.error) for r in self.failed if not r.carried])

    def counts(self) -> tuple[int, int]:
        """이번에 실행한 명령의 (성공, 실패). 앞 수집에서 가져온 것은 빼고 센다."""
        new = [r for r in self.results if not r.carried]
        return sum(r.ok for r in new), sum(not r.ok for r in new)

    def state(self, login: str) -> str:
        """솔루션 하나의 결과 한마디."""
        got = [r.ok for r in self.results if r.login == login and not r.carried]
        if not got:
            return "대상 없음"
        return "완료" if all(got) else f"일부 실패 {got.count(False)}/{len(got)}" if any(got) else "실패"

    @property
    def failed(self) -> list[CommandResult]:
        return [r for r in self.results if not r.ok]


def plan(cfg: SiteConfig) -> list[tuple[str, str]]:
    auto = [("G450 (CM 에서 찾은 장비마다)", c) for c in PROFILES["g450"].commands] if cfg.gateway_user else []
    return ([("sat", c) for c in cfg.sat_plan] + [("shell", c) for c in cfg.shell_commands] + auto
            + [(d.label, c) for d in cfg.devices for c in d.profile.commands])


def _unique(out: Path, stem: str, suffix: str) -> Path:
    p = out / f"{stem}{suffix}"
    n = 2
    while p.exists():
        p = out / f"{stem}_{n}{suffix}"
        n += 1
    return p


def collect(cfg: SiteConfig, transport: Transport, out_root: str | Path = "out",
            now: datetime | None = None, log: Callable[[str], None] = print,
            pin: str = "", connect: Callable[[Device], Transport] | None = None,
            only: set[str] | None = None,
            progress: Callable[[str, str], None] = lambda login, state: None,
            standby_pin: str = "") -> CollectResult:
    """CM 을 먼저, 이어서 cfg.devices 를 차례로 수집한다.

    pin: 5022 접속 때 묻는 SAT PIN (묻지 않는 계정이면 빈칸). 파일·로그에 남기지 않는다.
    standby_pin: 절체로 CM Standby 줄의 서버가 Active 일 때 쓰는 PIN.
    connect: 장비 → 접속 (cfg.devices 가 있을 때 필요). 한 장비가 실패해도 다음 장비로 넘어간다.
    only: 수집할 솔루션(Login.key). 나머지는 같은 날 앞 수집의 결과를 가져와 폴더 하나로 완성한다.
    progress: 솔루션마다 상태가 바뀔 때 (Login.key, 상태).
    중지(Stopped)하면 받은 것까지만 저장하고 끝낸다."""
    now = now or datetime.now()
    before = None
    duplicated = any(d.type == STANDBY for d in cfg.devices)
    if only is not None:
        before = runs.latest(out_root, cfg.name)
        rest = {n.key for n in cfg.logins} - only
        cfg = cfg.select(only)
    out = Path(out_root) / cfg.name / now.strftime("%Y%m%d_%H%M")
    out.mkdir(parents=True, exist_ok=True)
    result = CollectResult(out_dir=out, when=now)
    if before and before.when.date() == now.date():
        _carry_over(before, rest, out, result, log)

    current = CM_LOGIN
    registered = transport  # CM 줄에 등록한 서버
    swapped = False
    try:
        if cfg.sat_plan or cfg.shell_commands:
            progress(CM_LOGIN, "수집 중")
        if cfg.sat_plan and duplicated and _role(cfg, transport, log) == "standby":
            other = next((d for d in cfg.devices if d.type == STANDBY), None)
            if other is None or connect is None:
                why = "등록한 CM 이 지금 Standby 입니다. CM Standby 도 함께 골라 다시 수집하세요"
                result.results += [CommandResult("sat", c, False, error=why) for c in cfg.sat_plan]
                log(f"  실패: {why}")
                cfg = replace(cfg, sat_commands=[], gateway_user="")
            else:  # 절체된 상태: 두 서버의 역할을 바꾼다
                log(f"[CM] SAT·셸 명령은 {other.name} ({other.host}) 에서 실행합니다")
                transport, pin, swapped = connect(replace(other, sat_port=cfg.port)), standby_pin, True
        if cfg.sat_plan:
            _collect_sat(cfg, transport, out, now, result, log, pin)
        for cmd in cfg.shell_commands:
            log(f"[shell] {cmd}")
            try:
                text = shell.exec_command(transport, cmd, cfg.timeout)
            except Stopped:
                raise
            except CollectError as e:
                result.results.append(CommandResult("shell", cmd, False, error=str(e)))
                log(f"  실패: {e}")
                continue
            p = _unique(out, "shell_" + file_stem(cmd), ".txt")
            p.write_text(text, encoding="utf-8")
            result.results.append(CommandResult("shell", cmd, True, files=[p.name]))
            if cmd == certs.LIST_COMMAND:
                _collect_cert_dates(cfg, transport, out, now, text, result, log)
        transport.close()
        if cfg.sat_plan or cfg.shell_commands:
            progress(CM_LOGIN, result.state(CM_LOGIN))
        if cfg.gateway_user:
            current = GATEWAY_LOGIN
            progress(current, "수집 중")
            for device in _found_gateways(cfg, out, result, log):
                _collect_device(cfg, device, connect, out, result, log)
            progress(current, result.state(current))
        for device in cfg.devices:
            current = device.login_key
            progress(current, "수집 중")
            if device.type == STANDBY and swapped:
                _collect_device(cfg, replace(device, name="CM", login=device.login_key), lambda d: registered,
                                out, result, log)
            else:
                _collect_device(cfg, device, connect, out, result, log)
            progress(current, result.state(current))
    except Stopped:
        result.stopped = True
        progress(current, "중지")
        log("중지했습니다. 받은 결과까지만 저장합니다.")
    finally:
        transport.close()
        registered.close()
        _write_manifest(cfg, out, now, result)
    return result


def _role(cfg: SiteConfig, transport: Transport, log) -> str:
    """CM 줄에 등록한 서버의 지금 역할: 'active' | 'standby' | '' (알 수 없음)."""
    try:
        role = duplex.role(shell.exec_command(transport, "statapp", cfg.timeout))
    except Stopped:
        raise
    except CollectError as e:
        log(f"[CM] Active/Standby 를 확인하지 못함: {e}")
        return ""
    log("[CM] " + (role.capitalize() if role else "Active/Standby 를 알 수 없음, 등록한 대로 진행"))
    return role


def _carry_over(before: runs.Run, logins: set[str], out: Path, result: CollectResult, log) -> None:
    """이번에 고르지 않은 솔루션의 앞 결과를 복사한다 (일부만 다시 수집해도 점검 결과가 빠지지 않게)."""
    names = set()
    for c in before.commands:
        if c["kind"] == "device" and not c.get("login"):
            continue  # 솔루션을 알 수 없는 예전 기록
        r = CommandResult(**{k: v for k, v in c.items() if k in CommandResult.__dataclass_fields__})
        if r.login not in logins:
            continue
        for f in r.files:
            if before.folder.resolve() != out.resolve() and (before.folder / f).is_file():
                shutil.copy2(before.folder / f, out / f)
        r.carried = True
        result.results.append(r)
        names.add(r.device or "CM")
    if names:
        log(f"{before.when:%H:%M} 수집에서 가져옴: {', '.join(sorted(names))}")


def _found_gateways(cfg: SiteConfig, out: Path, result: CollectResult, log) -> list[Device]:
    """list media-gateway 결과에서 접속할 G450·G430. 접속할 수 없는 것은 실패로 남긴다."""
    if not cfg.gateway_user:
        return []

    def fail(where: str, why: str) -> None:
        result.results.append(CommandResult("device", "show system 등", False, error=why, device=where,
                                            login=GATEWAY_LOGIN))
        log(f"  {where}: {why}")

    got = next((r for r in result.results if r.kind == "sat" and r.ok and r.command.lower() == gateways.COMMAND), None)
    text = "".join((out / f).read_text(encoding="utf-8") for f in got.files if f.endswith(".txt")) if got else ""
    if not gateways.looks_like(text):
        fail("G450 자동 찾기", f"CM 에서 {gateways.COMMAND} 결과를 받지 못해 찾지 못함")
        return []
    listed = gateways.parse(text)
    if listed.unparsed:
        fail("G450 자동 찾기", f"해석 못 한 줄 {len(listed.unparsed)}개: 빠진 장비가 있을 수 있음")
    manual = {d.host for d in cfg.devices}
    found = []
    for g in listed.gateways:
        d = gateways.to_device(g, cfg.gateway_user, cfg.gateway_port)
        if g.address in manual:
            continue  # 직접 등록한 장비로 수집
        if g.type not in gateways.SUPPORTED:
            fail(f"{g.type.upper()} {d.name}", "G450·G430 이 아니라 수집하지 않음")
        elif not g.registered or not g.address:
            fail(d.label, "CM 에 등록되지 않은 상태라 접속하지 않음" if not g.registered else "IPv4 주소가 없음")
        else:
            found.append(d)
    log(f"CM 에서 찾은 게이트웨이 {len(listed.gateways)}대 중 {len(found)}대에 접속")
    return found


def _collect_device(cfg: SiteConfig, device: Device, connect, out: Path, result: CollectResult, log) -> None:
    """장비 하나: 접속 → 묶음마다 명령 실행 → 묶음당 파일 하나."""
    def fail(commands, why: str) -> None:
        for c in commands:
            result.results.append(CommandResult("device", c, False, error=why, device=device.label,
                                                login=device.login_key))
        log(f"  실패: {why}")

    log(f"[{device.label}] 접속")
    if connect is None:
        return fail(device.profile.commands, "접속 정보 없음")
    transport = None
    left = list(device.profile.commands)
    try:
        transport = connect(device)
        if device.profile.interactive:
            sess = shell.ShellSession(transport.open_channel(), cfg.timeout)
            sess.login()
            run = sess.run
        else:
            def run(cmd: str) -> str:
                return shell.exec_command(transport, cmd, cfg.timeout)
        for group in device.profile.groups:
            got: list[tuple[str, str]] = []
            try:
                for cmd in group.commands:
                    log(f"[{device.label}] {cmd}")
                    output = run(cmd)
                    left.remove(cmd)
                    why = shell.failed(output)
                    if why:
                        fail([cmd], why)
                    else:
                        got.append((cmd, output))
            finally:  # 중간에 끊겨도 받은 명령은 남긴다
                if got:
                    _save_group(device, group, got, out, result, fail)
    except Stopped:
        raise
    except CollectError as e:
        fail(left, str(e))
    finally:
        if transport is not None:
            transport.close()


def _save_group(device: Device, group, got: list[tuple[str, str]], out: Path, result: CollectResult, fail) -> None:
    text = shell.screen_text(device, got)
    p = _unique(out, f"{group.stem}_{device.name}", ".txt")
    p.write_text(text, encoding="utf-8")
    if group.recognized(text):
        result.results += [CommandResult("device", c, True, files=[p.name] if n == 0 else [], device=device.label,
                                         login=device.login_key)
                           for n, (c, _) in enumerate(got)]
    else:
        fail([c for c, _ in got], f"{device.profile.label} 출력으로 읽히지 않음: 장비 종류를 확인하세요 ({p.name})")


def _collect_sat(cfg, transport, out, now, result, log, pin="") -> None:
    if cfg.terminal == "sunt":
        return _collect_sunt(cfg, transport, out, result, log, pin)
    try:
        sess = SatSession(transport.open_channel(), cfg.terminal, cfg.timeout, pin)
        sess.login()
    except Stopped:
        raise
    except CollectError as e:
        for cmd in cfg.sat_plan:
            result.results.append(CommandResult("sat", cmd, False, error=f"SAT 접속 실패: {e}"))
        log(f"[sat] 접속 실패: {e}")
        return
    try:
        for cmd in cfg.sat_plan:
            if trunks.is_sweep(cmd):
                result.results.append(CommandResult("sat", cmd, False, error="terminal = sunt 에서만 지원"))
                continue
            log(f"[sat] {cmd}")
            try:
                raw, res = sess.run(cmd)
            except Stopped:
                raise
            except CollectError as e:
                result.results.append(CommandResult("sat", cmd, False, error=str(e)))
                log(f"  실패: {e}")
                continue
            stem = file_stem(cmd)
            raw_p = _unique(out, stem, ".ossi.txt")
            raw_p.write_text(raw, encoding="utf-8")
            files = [raw_p.name]
            if res.ok:
                f_p = _unique(out, stem, ".txt")
                f_p.write_text(ossi.to_fields_text(res, fields_header(now)), encoding="utf-8")
                files.append(f_p.name)
            else:
                log(f"  오류 응답: {'; '.join(res.errors)}")
            result.results.append(CommandResult("sat", cmd, res.ok, files, len(res.records),
                                                "; ".join(res.errors)))
    finally:
        sess.logout()


def _collect_cert_dates(cfg, transport, out, now, list_text, result, log) -> None:
    """tlscertmanage -l 에 나온 인증서마다 openssl 로 만료일을 읽어 요약 파일 하나로 저장."""
    targets = [(p, "CA") for p in certs.cert_paths(list_text)]
    found = []
    for d in certs.id_dirs(list_text):  # 서버/애플리케이션 인증서
        try:
            ls_out = transport.exec(safety.check_shell(certs.ls_command(d)), cfg.timeout)
        except Stopped:
            raise
        except (safety.NotAllowed, CollectError) as e:
            log(f"  {d} 목록 실패: {e}")
            found.append(certs.CertDate(d, kind="ID", error=str(e)))
            continue
        if certs.ls_error(ls_out):
            log(f"  {d} 목록 실패: {certs.ls_error(ls_out)}")
            found.append(certs.CertDate(d, kind="ID", error=certs.ls_error(ls_out)))
        targets += [(p, "체인" if "chain" in p.rsplit("/", 1)[-1].lower() else "ID")
                    for p in certs.ls_cert_files(d, ls_out)]
    if not targets and not found:
        return
    for path, kind in targets:
        cmd = certs.date_command(path)
        try:
            safety.check_shell(cmd)
            c = certs.parse_openssl(path, transport.exec(cmd, cfg.timeout))
        except Stopped:
            raise
        except (safety.NotAllowed, CollectError) as e:
            c = certs.CertDate(path, error=str(e))
        c.kind = kind
        found.append(c)
    result.certs = found
    p = _unique(out, "cert_dates", ".txt")
    p.write_text(certs.summary(found, now), encoding="utf-8")
    bad = [c for c in found if c.not_after is None]
    log(f"[shell] 인증서 만료일 {len(found) - len(bad)}/{len(found)}건 → {p.name}")
    result.results.append(CommandResult("shell", "인증서 만료일 (openssl x509)", not bad, files=[p.name],
                                        records=len(found), error=f"{len(bad)}건 읽기 실패" if bad else ""))


def _collect_sunt(cfg, transport, out, result, log, pin="") -> None:
    """sunt 화면 방식: 페이지를 넘기며 화면을 텍스트로 모아 ASA screen capture 모양으로 저장."""
    try:
        sess = SuntSession(transport.open_channel(), cfg.timeout,
                           next_page_key=cfg.next_page_key, cancel_key=cfg.cancel_key,
                           submit_key=cfg.submit_key, pin=pin)
        sess.login()
    except Stopped:
        raise
    except CollectError as e:
        for cmd in cfg.sat_plan:
            result.results.append(CommandResult("sat", cmd, False, error=f"SAT 접속 실패: {e}"))
        log(f"[sat] 접속 실패: {e}")
        return
    try:
        sweeps = [c for c in cfg.sat_plan if trunks.is_sweep(c)]
        for cmd in cfg.sat_plan:
            if cmd not in sweeps:
                _run_sunt(sess, cmd, out, result, log)
        for cmd in sweeps:  # 그룹 목록이 필요해 마지막에
            _sweep_trunks(sess, cmd, out, result, log)
    finally:
        sess.logoff()


def _run_sunt(sess: SuntSession, cmd: str, out: Path, result: CollectResult, log) -> tuple[CommandResult, str]:
    """명령 하나 실행·저장. (결과, 화면 텍스트). 응답 시간 초과는 files 가 빈 실패로 남긴다."""
    log(f"[sat] {cmd}")
    text = ""
    sent = datetime.now()
    try:
        res = sess.run(cmd)
    except Stopped:
        raise
    except CollectError as e:
        r = CommandResult("sat", cmd, False, error=str(e))
        log(f"  실패: {e}")
        if sess.received:  # 원인 확인용. 분석에는 쓰지 않는다
            _unique(out, file_stem(cmd) + "_failed", ".sunt.log").write_bytes(sess.received.encode("latin-1", "replace"))
    else:
        stem = file_stem(cmd)
        raw_p = _unique(out, stem, ".sunt.log")
        raw_p.write_bytes(res.raw.encode("latin-1", "replace"))
        files = [raw_p.name]
        if res.pages:
            text = res.screen_text()
            if cmd.lower() == systime.TIME:
                text += systime.pc_line(sent, datetime.now())
            txt = _unique(out, stem, ".txt")
            txt.write_text(text, encoding="utf-8")
            files.append(txt.name)
        if not res.ok:
            log(f"  결과 메시지: {res.message}")
        r = CommandResult("sat", cmd, res.ok, files, len(res.pages), "" if res.ok else res.message)
    result.results.append(r)
    return r, text


def _sweep_trunks(sess: SuntSession, cmd: str, out: Path, result: CollectResult, log) -> None:
    """status trunk all|sip → 그룹마다 status trunk <번호>. 이미 조회한 그룹은 건너뛴다."""
    def fail(command: str, why: str) -> None:
        result.results.append(CommandResult("sat", command, False, error=why))
        log(f"  {command}: {why}")

    got = next((r for r in result.results if r.ok and r.command.lower() == trunks.LIST_COMMAND), None)
    if got is None:
        got, list_text = _run_sunt(sess, trunks.LIST_COMMAND, out, result, log)
    else:
        list_text = "".join((out / f).read_text(encoding="utf-8") for f in got.files if f.endswith(".txt"))
    if not got.ok:
        return fail(cmd, f"{trunks.LIST_COMMAND} 실패로 그룹을 찾지 못함")
    groups, unknown = trunks.group_numbers(list_text, cmd)
    if unknown:
        fail(cmd, f"{trunks.LIST_COMMAND} 에서 해석 못 한 줄 {unknown}개: 빠진 그룹이 있을 수 있음")
    done = {r.command.lower() for r in result.results if r.ok}
    todo = [g for g in groups if f"status trunk {g}" not in done]
    timeouts = 0
    for n, g in enumerate(todo, 1):
        log(f"트렁크 그룹 {n}/{len(todo)}")
        r, text = _run_sunt(sess, f"status trunk {g}", out, result, log)
        if r.ok and not trunks.is_group_screen(text, g):
            r.ok, r.error = False, "요청한 그룹의 화면이 아님"
            log(f"  실패: {r.error}")
        timeouts = 0 if r.files else timeouts + 1
        if timeouts == 2 and n < len(todo):  # 연결이 끊긴 채 그룹마다 시간 초과를 기다리지 않게
            for rest in todo[n:]:
                fail(f"status trunk {rest}", "앞 그룹이 연속 응답 없음: 조회하지 않음")
            return


def _write_manifest(cfg: SiteConfig, out: Path, now: datetime, result: CollectResult) -> None:
    data = {
        "tool": f"pbx-ops {__version__}",
        "site": cfg.name,
        "collected_at": now.isoformat(timespec="seconds"),
        "stopped": result.stopped,
        # 접속 IP·계정·비밀번호는 기록하지 않음
        "commands": [r.__dict__ for r in result.results],
    }
    (out / "manifest.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
