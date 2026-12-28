"""CM 외 장비(G450, AES, SM, Astra CTI, 녹취)의 종류별 수집 명령.

명령은 여기 적힌 조회 명령만 쓴다. 사이트 설정에서는 장비의 종류·주소·계정만 정하고 명령은 바꿀 수 없다.
묶음 하나가 파일 하나가 된다 (기존 해석기가 읽는 단위와 같음).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..astra import mprc
from ..aura import status as aura
from ..cm_shell import duplex
from ..g450 import show as g450
from ..linux import resources
from ..report_fill import vtm

_RESOURCES = ("top -b -n 1", "free -h", "df -h")


@dataclass(frozen=True)
class Group:
    stem: str  # 파일 이름 앞부분
    commands: tuple[str, ...]
    recognized: Callable[[str], bool]  # 받은 글자가 이 장비의 출력이 맞는지


@dataclass(frozen=True)
class Profile:
    label: str
    groups: tuple[Group, ...]
    linux: bool = True
    interactive: bool = True  # False: 대화형 화면 없이 명령만 실행 (CM 셸)

    @property
    def commands(self) -> tuple[str, ...]:
        return tuple(c for g in self.groups for c in g.commands)


def _aura(product: str) -> Callable[[str], bool]:
    return lambda text: aura.product(text, aura.split_commands(text)[1]) == product


STANDBY = "cm2"  # 이중화 CM 의 다른 한 대. SAT 는 Active 에서만 실행한다
PROFILES: dict[str, Profile] = {
    STANDBY: Profile("CM Standby", (Group("cm_standby", duplex.COMMANDS, duplex.looks_like),), interactive=False),
    "g450": Profile("G450", (Group("g450", ("show system", "show mgc", "show faults"), g450.looks_like_g450),),
                    linux=False),
    "aes": Profile("AES", (Group("aes", ("swversion", "statapp"), _aura("AES")),)),
    "sm": Profile("SM", (Group("sm", ("swversion", "statapp"), _aura("SM")),)),
    "astra": Profile("Astra CTI", (Group("astra", ("astramprc.sh",), mprc.looks_like),
                                   Group("astra_resource", _RESOURCES, resources.looks_like))),
    "vtm": Profile("녹취", (Group("vtm", _RESOURCES + ("last -F reboot", "ps -ef | grep -i sql", "ss -nlpt"),
                                vtm.looks_like),)),
}
CM_LOGIN = ""  # CM 의 비밀번호 이름
GATEWAY_LOGIN = "gateways"  # CM 에서 찾은 G450 들이 같이 쓰는 비밀번호의 이름 (장비 이름으로는 못 씀)
ALLOWED = frozenset(c for p in PROFILES.values() for c in p.commands)


@dataclass
class Device:
    name: str
    type: str  # PROFILES 의 키
    host: str
    username: str
    port: int = 22
    login: str = ""  # 비밀번호를 찾는 이름 (빈칸이면 name). CM 에서 찾은 gateway 는 모두 GATEWAY_LOGIN
    sat_port: int = 0  # SAT 접속에 쓸 때만 (0 이면 port)

    @property
    def profile(self) -> Profile:
        return PROFILES[self.type]

    @property
    def label(self) -> str:
        return f"{self.profile.label} {self.name}"

    @property
    def login_key(self) -> str:
        return self.login or self.name


@dataclass(frozen=True)
class Login:
    """비밀번호를 따로 넣는 단위. 솔루션마다 하나이고 서로 물려쓰지 않는다."""

    key: str  # CM_LOGIN | GATEWAY_LOGIN | 장비 이름
    label: str
    host: str
    username: str
    pin: bool = False  # SAT PIN 칸이 있는 솔루션 (CM 과 CM Standby)
