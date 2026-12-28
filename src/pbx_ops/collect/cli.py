"""pbx-ops collect: 설정 파일의 조회 명령을 SSH 로 실행해 결과를 점검 PC 에 저장.

  pbx-ops collect --config site.ini --dry-run     # 접속 없이 실행할 명령만 확인
  pbx-ops collect --config site.ini               # 비밀번호는 실행 시 입력
  pbx-ops collect --config site.ini --password-env PBX_PW
  pbx-ops collect --config site.ini --analyze --template 양식.xlsx   # 수집→분석→보고서
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

from . import pipeline, trunks
from .devices import CM_LOGIN, STANDBY, Device
from .config import ConfigError, load_config
from .runner import collect, plan
from .transport import CollectError, ParamikoTransport


def _confirm(msg: str) -> bool:
    print(msg)
    return input("이 장비가 맞으면 yes 입력: ").strip().lower() == "yes"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pbx-ops collect", description="CM·G450·AES·SM·CTI·녹취 조회 명령 자동 수집 (조회 명령만 허용)")
    p.add_argument("--check-ssh", action="store_true", help="SSH 모듈(paramiko) 포함 여부만 확인")
    p.add_argument("--config", help="사이트 설정 파일(.ini). 점검 PC 에만 보관")
    p.add_argument("--out", default="out", help="저장 폴더 (기본 out → out/<사이트>/<날짜_시각>/)")
    p.add_argument("--dry-run", action="store_true", help="접속하지 않고 실행할 명령만 출력")
    p.add_argument("--password-env", metavar="VAR", help="비밀번호를 읽을 환경변수 이름 (없으면 입력 받음). CM 외 장비는 VAR_<장비 이름>, G450 자동 찾기는 VAR_gateways")
    p.add_argument("--pin-env", metavar="VAR", help="SAT PIN 을 읽을 환경변수 이름 (PIN 을 묻는 계정만)")
    p.add_argument("--known-hosts", help="호스트 키 저장 파일 (기본: 설정 파일 옆 known_hosts)")
    p.add_argument("--analyze", action="store_true", help="수집 후 SAT 결과를 분석해 저장 폴더에 analysis.md 저장")
    p.add_argument("--template", help="수집 후 이 점검 보고서 양식(xlsx)을 채워 저장 폴더에 저장 (원본 수정 안 함)")
    p.add_argument("--report-out", help="채운 보고서 경로 (기본: 저장폴더/점검보고서_날짜.xlsx)")
    p.add_argument("--mark", choices=["ok", "check"], default="ok", help="보고서 Status 표시: ok=OK(기본), check=✓")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.check_ssh:
        try:
            import paramiko
        except ImportError:
            print("paramiko 없음 (pip install paramiko)", file=sys.stderr)
            return 1
        print(f"paramiko {paramiko.__version__}")
        return 0
    if not args.config:
        parser.error("--config 가 필요합니다")
    try:
        cfg = load_config(args.config)
    except (ConfigError, OSError) as e:
        print(f"설정 오류: {e}", file=sys.stderr)
        return 2

    if args.template and not Path(args.template).is_file():
        print(f"보고서 양식 파일이 없습니다: {args.template}", file=sys.stderr)
        return 2

    steps = plan(cfg)
    print(f"사이트: {cfg.name}  (SAT 포트 {cfg.port}, 셸 포트 {cfg.shell_port})")
    for kind, cmd in steps:
        print(f"  [{kind}] {cmd}{trunks.describe(cmd)}")
    if args.dry_run:
        print("--dry-run: 접속하지 않았습니다.")
        return 0

    pin = ""
    if args.pin_env:
        pin = os.environ.get(args.pin_env, "")
        if not pin:
            print(f"환경변수 {args.pin_env} 가 비어 있습니다", file=sys.stderr)
            return 2
    if args.password_env:
        password = os.environ.get(args.password_env, "")
        if not password:
            print(f"환경변수 {args.password_env} 가 비어 있습니다", file=sys.stderr)
            return 2
    else:
        password = getpass.getpass(f"{cfg.username} 비밀번호: ")
        if cfg.sat_plan and not pin:
            pin = getpass.getpass("SAT PIN (묻지 않는 계정이면 Enter): ")

    others = [n for n in cfg.logins if n.key != CM_LOGIN]
    passwords = {n.key: os.environ.get(f"{args.password_env}_{n.key}", "") if args.password_env
                 else getpass.getpass(f"{n.label} ({n.username}) 비밀번호: ") for n in others}
    missing = [n for n in others if not passwords[n.key]]
    if missing:
        print("비밀번호가 없습니다: " + ", ".join(n.label for n in missing), file=sys.stderr)
        return 2

    standby_pin = ""
    if cfg.sat_plan and any(d.type == STANDBY for d in cfg.devices):
        standby_pin = (os.environ.get(f"{args.pin_env}_STANDBY", "") if args.pin_env or args.password_env
                       else getpass.getpass("CM Standby SAT PIN (묻지 않는 계정이면 Enter): "))

    known = args.known_hosts or str(Path(args.config).resolve().parent / "known_hosts")
    try:
        transport = ParamikoTransport(cfg.host, cfg.username, password, cfg.port, cfg.shell_port,
                                      cfg.host_key, known, cfg.timeout, _confirm)
    except CollectError as e:
        print(e, file=sys.stderr)
        return 2
    finally:
        password = ""

    def connect(d: Device) -> ParamikoTransport:
        return ParamikoTransport(d.host, d.username, passwords[d.login_key], d.sat_port or d.port, d.port,
                                 cfg.host_key, known, cfg.timeout, _confirm)

    res = collect(cfg, transport, args.out, pin=pin, connect=connect, standby_pin=standby_pin)
    ok, bad = res.counts()
    print(f"\n저장: {res.out_dir}  (성공 {ok} / 실패 {bad})")
    for line in res.failure_lines():
        print(f"  {line}")
    post_ok = True
    if args.analyze or args.template:
        post = pipeline.run(res, args.analyze, args.template, args.report_out, args.mark, cfg.cycle,
                            cfg.astra_zero_ok)
        for m in post.messages:
            print(m)
        post_ok = post.ok
    return 1 if res.failed or not post_ok else 0


if __name__ == "__main__":
    raise SystemExit(main())
