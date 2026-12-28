from datetime import datetime

import pytest

from pbx_ops.collect import certs, safety
from pbx_ops.collect.config import parse_config
from pbx_ops.collect.runner import collect
from pbx_ops.collect.transport import FakeTransport, ScriptedChannel

TLS = "sudo -n /opt/ecs/sys/tlscertmanage -l"  # CM 별칭의 실제 경로
# 사내 CM 의 tlscertmanage -l 출력 형식 (2026-12-10, 경로·issuer 만 있음)
LIST_OUT = """
The following CA certificates are installed in /etc/aaa/CA:
1. /etc/aaa/CA/smgrCA.crt
issuer=CN = System Manager CA, OU = MGMT, O = AVAYA

The following CA certificates are installed in /etc/opt/ecs/certs/cm/CA:
1. /etc/opt/ecs/certs/cm/CA/apr-ca.crt
issuer=C = US, O = Avaya Inc., OU = Avaya Product PKI, CN = Avaya Product Root CA
2. /etc/opt/ecs/certs/cm/CA/sip_product_root.crt
issuer=C = US, O = Avaya Inc., OU = SIP Product Certificate Authority, CN = SIP Product Certificate Authority
no CA certificates installed in repository /etc/opt/ecs/certs/messaging/CA

The following CA certificates are installed in /etc/opt/ecs/certs/web443/CA:
1. /etc/opt/ecs/certs/web443/CA/smgrCA.crt
issuer=CN = System Manager CA, OU = MGMT, O = AVAYA
"""

PATHS = ["/etc/aaa/CA/smgrCA.crt", "/etc/opt/ecs/certs/cm/CA/apr-ca.crt",
         "/etc/opt/ecs/certs/cm/CA/sip_product_root.crt", "/etc/opt/ecs/certs/web443/CA/smgrCA.crt"]


def test_cert_paths():
    assert certs.cert_paths(LIST_OUT) == PATHS


def test_parse_openssl_and_summary():
    now = datetime(2026, 12, 10)
    a = certs.parse_openssl("/a.crt", "subject=CN = System Manager CA\nnotAfter=Jan 15 03:04:05 2027 GMT\n")
    b = certs.parse_openssl("/b.crt", "subject=CN = Root\nnotAfter=Aug 14 00:00:00 2033 GMT\n")
    c = certs.parse_openssl("/c.crt", "Could not open file or uri for loading certificate\n")
    assert a.days_left(now) == 36 and b.not_after.year == 2033 and c.not_after is None
    text = certs.summary([b, c, a], now)
    lines = text.splitlines()
    assert "default.crt" in lines[1]
    assert "2027-01-15" in lines[3] and "확인필요" in lines[3]  # 가장 빠른 만료가 맨 위
    assert "OK" in lines[4] and "읽기실패" in lines[5]


@pytest.mark.parametrize("cmd", [certs.date_command(p) for p in PATHS] + [
    "tlscertmanage -l", "openssl x509 -noout -dates -in /etc/opt/ecs/certs/web443/server.pem"])
def test_cert_commands_allowed(cmd):
    assert safety.check_shell(cmd) == cmd


@pytest.mark.parametrize("cmd", [
    "tlscertmanage -r /etc/aaa/CA/smgrCA.crt",                     # 삭제
    "tlscertmanage -i /tmp/x.crt /tmp/y.crt",                       # 설치
    "openssl x509 -in /etc/aaa/CA/smgrCA.crt -out /tmp/x.crt",      # 파일 쓰기
    "openssl x509 -noout -enddate -in /etc/shadow",                 # 인증서 디렉터리 밖
    "openssl x509 -noout -enddate -in /etc/opt/ecs/certs/../../shadow.crt",
    "openssl x509 -noout -text -in /etc/aaa/CA/smgrCA.crt",          # 허용 안 한 옵션
    "openssl genrsa 2048",
])
def test_cert_commands_blocked(cmd):
    with pytest.raises(safety.NotAllowed):
        safety.check_shell(cmd)


ID_LS = {  # 사내 CM: cm·web443 ID 폴더만 내용 있음 (파일 이름은 가상)
    "/etc/opt/ecs/certs/cm/ID/": "total 4\n-rw-r--r--. 1 root root 1500 Nov 18 20:39 server.crt\n",
    "/etc/opt/ecs/certs/messaging/ID/": "total 0\n",
    "/etc/opt/ecs/certs/web443/ID/": ("total 12\n-rw-r--r-- 1 root root 1176 Nov 16 17:45 web.crt\n"
                                      "-rw-r--r-- 1 root root 1245 Nov 18 20:39 serverchain.crt\n"
                                      "-rw-r--r-- 1 root root 1176 Nov 16 17:45 default.crt\n"
                                      "-rw-r--r--. 1 root root 900 Nov 18 20:39 notes.txt\n"),
}


def test_id_dirs_and_ls_parse():
    assert certs.id_dirs(LIST_OUT) == list(ID_LS)
    assert certs.ls_cert_files("/etc/opt/ecs/certs/web443/ID/", ID_LS["/etc/opt/ecs/certs/web443/ID/"]) == \
        ["/etc/opt/ecs/certs/web443/ID/web.crt", "/etc/opt/ecs/certs/web443/ID/serverchain.crt"]
    assert certs.ls_cert_files("/x/", "ls: cannot open directory '/x/': Permission denied\n") == []


def test_collect_runs_openssl_per_cert(tmp_path):
    cfg = parse_config("[site]\nname = lab\nhost = 192.0.2.10\nusername = inspector\n"
                       "[shell]\ncommands =\n    tlscertmanage -l\n")
    shell = {TLS: LIST_OUT}
    shell.update({certs.ls_command(d): out for d, out in ID_LS.items()})
    ids = ["/etc/opt/ecs/certs/cm/ID/server.crt", "/etc/opt/ecs/certs/web443/ID/web.crt",
           "/etc/opt/ecs/certs/web443/ID/serverchain.crt"]
    for i, p in enumerate(PATHS + ids):
        shell[certs.date_command(p)] = f"subject=CN = c{i}\nnotAfter=Jan {i + 1} 00:00:00 {2027 + i} GMT\n"
    t = FakeTransport(ScriptedChannel("", {}), shell)
    res = collect(cfg, t, tmp_path, now=datetime(2026, 12, 10), log=lambda m: None)
    assert not res.failed
    text = (res.out_dir / "cert_dates.txt").read_text(encoding="utf-8")
    assert text.count("/etc/") == 7 and "2027-01-01" in text
    assert text.count(" ID   ") == 2 and text.count(" CA   ") == 4 and text.count(" 체인  ") == 1
    assert [c for c in t.executed if c.startswith("openssl")] == [certs.date_command(p) for p in PATHS + ids]


def test_real_cm_openssl_output():
    # 사내 CM dadmin 계정 실출력 (2026-12-10)
    out = "subject=CN = System Manager CA, OU = MGMT, O = AVAYA\nnotAfter=Nov 19 19:50:08 2051 GMT\n"
    c = certs.parse_openssl("/etc/aaa/CA/smgrCA.crt", out)
    assert c.not_after == datetime(2051, 11, 19, 19, 50, 8)
    assert c.subject == "CN = System Manager CA, OU = MGMT, O = AVAYA"


def test_unread_id_folder_is_not_ok(tmp_path):
    """서버 인증서 폴더를 못 읽으면 나머지가 정상이어도 OK 가 아니다."""
    now = datetime(2026, 12, 10)
    cfg = parse_config("[site]\nname = lab\nhost = 192.0.2.10\nusername = inspector\n"
                       "[shell]\ncommands =\n    tlscertmanage -l\n")
    shell = _cert_shell(["Jan 1 00:00:00 2030"] * 7)
    d = "/etc/opt/ecs/certs/web443/ID/"
    denied = f"\n[stderr]\nls: cannot open directory '{d}': Permission denied\n"
    for i, out in enumerate((denied, None)):
        shell[certs.ls_command(d)] = out
        if out is None:
            del shell[certs.ls_command(d)]
        res = collect(cfg, FakeTransport(ScriptedChannel("", {}), shell), tmp_path / str(i), now=now, log=lambda m: None)
        item = certs.item_summary(res.certs, now)
        assert item.status == "확인필요" and "읽기 실패 1개" in item.detail
        again, _ = certs.parse_summary((res.out_dir / "cert_dates.txt").read_text(encoding="utf-8"))
        assert any(c.path == d and c.error for c in again)
    assert certs.item_summary([], now).status == "확인필요"


def _cert_shell(dates):
    shell = {TLS: LIST_OUT}
    shell.update({certs.ls_command(d): out for d, out in ID_LS.items()})
    ids = ["/etc/opt/ecs/certs/cm/ID/server.crt", "/etc/opt/ecs/certs/web443/ID/web.crt",
           "/etc/opt/ecs/certs/web443/ID/serverchain.crt"]
    for p, d in zip(PATHS + ids, dates):
        shell[certs.date_command(p)] = f"subject=CN = x\nnotAfter={d} GMT\n" if d else "unable to load certificate\n"
    return shell


def test_item_summary_ok_and_check(tmp_path):
    now = datetime(2026, 12, 10)
    far = ["Jan 1 00:00:00 2030"] * 7
    t = FakeTransport(ScriptedChannel("", {}), _cert_shell(far))
    cfg = parse_config("[site]\nname = lab\nhost = 192.0.2.10\nusername = inspector\n"
                       "[shell]\ncommands =\n    tlscertmanage -l\n")
    res = collect(cfg, t, tmp_path / "ok", now=now, log=lambda m: None)
    it = certs.item_summary(res.certs, now)
    assert it.status == "OK" and it.count == 7 and it.item == "인증서"
    assert "가장 빠른 만료 2030-01-01" in it.detail

    near = far[:4] + ["Feb 15 08:00:00 2027", "Jan 1 00:00:00 2030", None]
    res = collect(cfg, FakeTransport(ScriptedChannel("", {}), _cert_shell(near)), tmp_path / "near",
                  now=now, log=lambda m: None)
    it = certs.item_summary(res.certs, now)
    assert it.status == "확인필요" and it.issues == 2
    assert "2027-02-15 (ID cm/ID/server.crt, 67일)" in it.detail
    assert "90일 이내 1개" in it.detail and "읽기 실패 1개" in it.detail
