#!/usr/bin/env python3
# [가상 샘플] 실제 OVA 동봉 install_vm.py 가 아님. vmpatch 규칙 시험용으로 구조만 흉내 낸 파일.
import subprocess
import sys


def run(cmd):
    return subprocess.check_output(cmd, shell=True).decode()


def get_network_ifaces():
    # ifconfig 출력에서 인터페이스 이름을 뽑음 (net-tools 필요)
    out = run("ifconfig -a")
    ifaces = []
    for line in out.splitlines():
        if line and not line.startswith(" "):
            name = line.split(":")[0]
            if name != "lo":
                ifaces.append(name)
    return ifaces


class Smgr:
    def __init__(self, version):
        self.version = version

    def setSessionsTimeout(self, minutes):
        run("smgr-cli session-timeout %d" % minutes)

    def configure(self):
        if self.version.startswith("10.3"):
            self.setSessionsTimeout(30)
        print("configured")


def main():
    print("interfaces:", get_network_ifaces())
    Smgr(sys.argv[1] if len(sys.argv) > 1 else "10.3").configure()


if __name__ == "__main__":
    main()
