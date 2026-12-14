"""VM 배포 전 입력값 검사 (사용자 실패 사례 기반 규칙). 값은 모두 가상."""

from pbx_ops.deploycheck.core import CHECK, ERROR, OK, Plan, check, host_info, parse_df, parse_ip

DF = """Filesystem                 Size  Used Avail Use% Mounted on
/dev/mapper/rl-root         64G   56G  8.0G  88% /
/dev/mapper/rl-libvirt     500G  120G  380G  24% /var/lib/libvirt
tmpfs                      7.8G     0  7.8G   0% /dev/shm
"""
DF_ROOT_ONLY = """Filesystem             Size  Used Avail Use% Mounted on
/dev/mapper/rl-root     64G   56G  8.0G  88% /
"""
IP_BR = """lo               UNKNOWN        127.0.0.1/8 ::1/128
eno1             UP
br0              UP             192.0.2.20/24 fe80::1/64
br1              UP             198.51.100.20/24
virbr0           DOWN           192.168.122.1/24
"""
IP_ADDR = """1: lo: <LOOPBACK,UP> mtu 65536
    inet 127.0.0.1/8 scope host lo
4: br0: <BROADCAST,MULTICAST,UP> mtu 1500
    inet 192.0.2.20/24 brd 192.0.2.255 scope global br0
"""


def plan(**kw):
    p = Plan(product="cm", vm_name="cm01", ip="192.0.2.31", prefix="24", gateway="192.0.2.1",
             dns=["192.0.2.53"], host_ip="192.0.2.20", peer_ip="192.0.2.32", bridge="br0", disk_gb="100")
    for k, v in kw.items():
        setattr(p, k, v)
    return p


def levels(checks):
    return {c.item: c.level for c in checks}


def test_parsers():
    assert parse_df(DF) == (380.0, "/var/lib/libvirt")
    assert parse_df(DF_ROOT_ONLY) == (8.0, "/")
    ifs = parse_ip(IP_BR)
    assert str(ifs["br1"][0].network) == "198.51.100.0/24" and ifs["eno1"] == []
    assert str(parse_ip(IP_ADDR)["br0"][0]) == "192.0.2.20/24"


def test_all_ok():
    checks = check(plan(), host_info(DF, IP_BR))
    assert all(c.level == OK for c in checks), checks


def test_disk_shortage_case():
    lv = levels(check(plan(disk_gb="60"), host_info(DF_ROOT_ONLY, IP_BR)))
    assert lv["디스크"] == ERROR


def test_smgr_dns_zero_case():
    assert levels(check(plan(product="smgr", dns=["0.0.0.0"])))["DNS"] == ERROR
    assert levels(check(plan(product="smgr", dns=[])))["DNS"] == ERROR
    assert levels(check(plan(product="cm", dns=["0.0.0.0"])))["DNS"] == CHECK


def test_peer_ip_is_host_ip_case():
    c = [x for x in check(plan(peer_ip="192.0.2.20")) if x.item == "이중화 상대 IP"][0]
    assert c.level == ERROR and "호스트 IP" in c.message
    assert levels(check(plan(peer_ip="192.0.2.31")))["이중화 상대 IP"] == ERROR
    assert levels(check(plan(peer_ip="")))["이중화 상대 IP"] == CHECK  # 단독 구성일 수 있음


def test_wrong_bridge_case():
    c = [x for x in check(plan(bridge="br1"), host_info("", IP_BR)) if x.item == "브리지"][0]
    assert c.level == ERROR and "br0" in c.message
    assert levels(check(plan(bridge="br9"), host_info("", IP_BR)))["브리지"] == ERROR


def test_gateway_and_ip_errors():
    assert levels(check(plan(gateway="198.51.100.1")))["게이트웨이"] == ERROR
    assert levels(check(plan(ip="192.0.2.300")))["VM IP"] == ERROR
    assert levels(check(plan(prefix="255.255.255.0")))["게이트웨이"] == OK
    assert levels(check(plan(ip="192.0.2.20", peer_ip="")))["VM IP"] == ERROR  # 호스트 IP 와 같음


def test_without_host_outputs_asks_for_them():
    lv = levels(check(plan()))
    assert lv["디스크"] == CHECK and lv["브리지"] == CHECK
