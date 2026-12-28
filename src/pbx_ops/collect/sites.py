"""사이트 목록 (화면에서 추가·수정·삭제).

점검 PC 의 사용자 폴더에만 저장한다: 사이트마다 설정 파일(.ini) 하나.
  윈도우: %APPDATA%\\pbx-ops\\sites\\<이름>.ini   그 외: ~/.pbx-ops/sites/<이름>.ini
비밀번호는 설정 파일에 쓰지 않는다 (config.parse_config 가 password 키를 거부). 옆 <이름>.secrets 에 암호문만 둔다 (vault.py).
저장 전에 config.parse_config 로 검사하므로 조회 명령 제한·이름 규칙이 그대로 적용된다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from . import vault
from .devices import Device
from .config import ConfigError, SiteConfig, load_config, parse_config

# 기본 점검 명령 (예시 설정과 같은 구성. status trunk all = 트렁크 그룹마다 조회, trunks.py)
DEFAULT_SAT = ["list station", "display alarms", "list registered-ip-stations", "list trunk-group",
               "status media-gateways", "display holiday-table 1", "display capacity", "status health",
               "list configuration software long", "display time", "status aes link", "status aes cti", "status aes interface",
               "status trunk all"]
DEFAULT_SHELL = ["server", "statapp", "almdisplay", "tlscertmanage -l", "df -h", "chronyc sources -v", "ls -l /var/home/ftp/pub/"]


def missing_defaults(commands: list[str]) -> list[str]:
    """사이트의 SAT 명령에 없는 기본 명령 (프로그램을 바꾸면 기본 명령이 늘 수 있음)."""
    have = {" ".join(c.lower().split()) for c in commands}
    return [c for c in DEFAULT_SAT if c not in have]


def default_dir() -> Path:
    base = os.environ.get("APPDATA")
    return (Path(base) / "pbx-ops" / "sites") if base else (Path.home() / ".pbx-ops" / "sites")


@dataclass
class SiteForm:
    """화면 입력 칸 그대로의 값."""

    name: str = ""
    host: str = ""
    username: str = ""
    port: str = "5022"
    shell_port: str = "22"
    sat_commands: list[str] = field(default_factory=lambda: list(DEFAULT_SAT))
    shell_commands: list[str] = field(default_factory=lambda: list(DEFAULT_SHELL))
    cycle: str = "monthly"  # 점검 주기 monthly(매월) | quarterly(분기)
    astra_zero_ok: str = ""  # Astra CTI 에서 0 이어도 되는 프로세스 (쉼표 구분)
    devices: list[Device] = field(default_factory=list)  # CM 외 장비
    gateway_user: str = ""  # CM 에서 찾은 G450 에 쓸 계정 (빈칸이면 찾지 않음)
    gateway_port: str = "22"

    @classmethod
    def from_config(cls, cfg: SiteConfig) -> "SiteForm":
        return cls(cfg.name, cfg.host, cfg.username, str(cfg.port), str(cfg.shell_port),
                   list(cfg.sat_commands), list(cfg.shell_commands), cfg.cycle,
                   ", ".join(cfg.astra_zero_ok), list(cfg.devices), cfg.gateway_user, str(cfg.gateway_port))


def render_ini(form: SiteForm) -> str:
    def block(cmds: list[str]) -> str:
        return "".join(f"\n    {c.strip()}" for c in cmds if c.strip())

    return (
        "; pbx-ops 화면에서 만든 사이트 설정. 비밀번호는 여기에 쓰지 않음\n"
        "[site]\n"
        f"name = {form.name.strip()}\n"
        f"host = {form.host.strip()}\n"
        f"port = {form.port.strip() or '5022'}\n"
        f"shell_port = {form.shell_port.strip() or '22'}\n"
        f"username = {form.username.strip()}\n"
        "host_key = ask\n"
        f"cycle = {form.cycle.strip() or 'monthly'}\n\n"
        "[sat]\nterminal = sunt\nnext_page_key = esc[18~\n"
        f"commands ={block(form.sat_commands)}\n\n"
        f"[shell]\ncommands ={block(form.shell_commands)}\n"
        + (f"\n[astra]\nzero_ok = {form.astra_zero_ok.strip()}\n" if form.astra_zero_ok.strip() else "")
        + "".join(f"\n[device {d.name}]\ntype = {d.type}\nhost = {d.host}\nport = {d.port}\nusername = {d.username}\n"
                  for d in form.devices)
        + (f"\n[gateways]\nusername = {form.gateway_user.strip()}\nport = {form.gateway_port}\n"
           if form.gateway_user.strip() else "")
    )


def validate(form: SiteForm) -> SiteConfig:
    """저장 전 검사. 문제 있으면 ConfigError (화면에 그대로 보여 줄 문구)."""
    for label, v in (("포트", form.port), ("셸 포트", form.shell_port)):
        if v.strip() and not v.strip().isdigit():
            raise ConfigError(f"{label}는 숫자로 입력하세요")
    if any(ch in form.astra_zero_ok for ch in ";#\n"):
        raise ConfigError("Astra 프로세스 목록에 ; # 를 넣을 수 없습니다 (쉼표로 구분)")
    if any(ch in form.host for ch in " ;#\n"):
        raise ConfigError("주소에 공백이나 ; # 를 넣을 수 없습니다")
    if any(ch in form.gateway_user.strip() for ch in " ;#\n"):
        raise ConfigError("G450 계정에 공백이나 ; # 를 넣을 수 없습니다")
    for d in form.devices:
        if any(ch in d.name + d.host + d.username for ch in " ;#[]\n"):
            raise ConfigError(f"장비 '{d.name}' 의 이름·주소·계정에 공백이나 ; # [ ] 를 넣을 수 없습니다")
    return parse_config(render_ini(form))


def list_sites(directory: Path | None = None) -> dict[str, Path]:
    d = directory or default_dir()
    if not d.is_dir():
        return {}
    return {p.stem: p for p in sorted(d.glob("*.ini"))}


def load(name: str, directory: Path | None = None) -> SiteConfig:
    path = list_sites(directory).get(name)
    if path is None:
        raise ConfigError(f"사이트 '{name}' 가 없습니다")
    return load_config(path)


def save(form: SiteForm, directory: Path | None = None, old_name: str | None = None) -> Path:
    """검사 후 저장. 이름을 바꾸면 예전 파일은 지운다. 같은 이름의 다른 사이트는 덮어쓰지 않음."""
    cfg = validate(form)
    d = directory or default_dir()
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{cfg.name}.ini"
    if path.exists() and cfg.name != old_name:
        raise ConfigError(f"같은 이름의 사이트 '{cfg.name}' 가 이미 있습니다")
    path.write_text(render_ini(form), encoding="utf-8")
    if old_name and old_name != cfg.name:
        delete(old_name, d)
    return path


def delete(name: str, directory: Path | None = None) -> None:
    """설정과 저장된 비밀번호를 지운다."""
    ini = (directory or default_dir()) / f"{name}.ini"
    ini.unlink(missing_ok=True)
    vault.delete(ini)
