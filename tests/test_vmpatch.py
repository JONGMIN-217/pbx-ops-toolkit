import json
from pathlib import Path

import pytest

from pbx_ops.vmpatch.cli import main
from pbx_ops.vmpatch.engine import Rule, apply_rules
from pbx_ops.vmpatch.rules import BUILTIN_RULES, load_rules_file, select

SAMPLE = Path(__file__).parent.parent / "samples" / "vmpatch" / "virtual" / "install_vm.py"
ARGS = ["--product", "smgr", "--version", "10.3"]


@pytest.fixture
def script(tmp_path):
    p = tmp_path / "install_vm.py"
    p.write_bytes(SAMPLE.read_bytes())
    return p


def test_select_conditions():
    ids = lambda rs: {r.id for r in rs}  # noqa: E731
    assert ids(select(BUILTIN_RULES, None, "smgr", "10.3")) == {"network-ifaces", "smgr103-session-timeout"}
    assert ids(select(BUILTIN_RULES, "rocky", "smgr", "10.3.1")) == {"network-ifaces", "smgr103-session-timeout"}
    assert ids(select(BUILTIN_RULES, None, None, None)) == {"network-ifaces"}  # CM 기본
    assert ids(select(BUILTIN_RULES, None, "cm", "10.2")) == {"network-ifaces"}
    assert ids(select(BUILTIN_RULES, None, "SMGR", "10.30")) == {"network-ifaces"}  # 10.30 은 10.3 아님


def test_apply_and_result_runs(script, capsys):
    assert main([str(script)] + ARGS) == 0
    text = script.read_text(encoding="utf-8")
    assert "ifconfig" not in text
    assert "pass  # pbx-ops[smgr103-session-timeout]: self.setSessionsTimeout(30)" in text
    assert "    def setSessionsTimeout(self, minutes):" in text  # 정의부는 그대로
    compile(text, "install_vm.py", "exec")
    backups = list(script.parent.glob("install_vm.py.bak-*"))
    assert len(backups) == 1 and backups[0].read_bytes() == SAMPLE.read_bytes()


def test_idempotent(script, capsys):
    main([str(script)] + ARGS)
    once = script.read_bytes()
    capsys.readouterr()
    assert main([str(script)] + ARGS) == 0
    out = capsys.readouterr().out
    assert out.count("이미 적용됨") == 2 and "변경 없음" in out
    assert script.read_bytes() == once
    assert len(list(script.parent.glob("install_vm.py.bak-*"))) == 1


def test_dry_run_does_not_write(script, capsys):
    assert main([str(script), "--dry-run"] + ARGS) == 0
    assert script.read_bytes() == SAMPLE.read_bytes()
    assert "pass  # pbx-ops[smgr103-session-timeout]" in capsys.readouterr().out
    assert not list(script.parent.glob("*.bak-*"))


def test_crlf_preserved(tmp_path):
    p = tmp_path / "install_vm.py"
    p.write_bytes(SAMPLE.read_bytes().replace(b"\n", b"\r\n"))
    assert main([str(p)] + ARGS) == 0
    data = p.read_bytes()
    assert b"\r\n" in data and data.count(b"\n") == data.count(b"\r\n")


def test_not_found_required(tmp_path, capsys):
    p = tmp_path / "install_vm.py"
    p.write_text("print('nothing here')\n", encoding="utf-8")
    assert main([str(p)] + ARGS) == 1
    assert "대상 없음" in capsys.readouterr().out


def test_multiline_call_refused(tmp_path, capsys):
    p = tmp_path / "install_vm.py"
    p.write_text("def f(s):\n    s.setSessionsTimeout(\n        30)\n", encoding="utf-8")
    assert main([str(p), "--product", "smgr", "--version", "10.3"]) == 2
    assert p.read_text(encoding="utf-8").count("pbx-ops") == 0


def test_function_with_decorator_and_nested(tmp_path):
    src = (
        "import os\n\n"
        "class A:\n"
        "    @staticmethod\n"
        "    def get_network_ifaces():\n"
        "        def inner():\n"
        "            return 1\n"
        "\n"
        "        return [inner()]\n"
        "\n"
        "    def other(self):\n"
        "        return 2\n"
    )
    rule = Rule(id="t", kind="replace_function", description="d", function="get_network_ifaces",
                replacement="@staticmethod\ndef get_network_ifaces():\n    return ['eth0']\n")
    out, ch = apply_rules(src, [rule])
    assert ch[0].status == "applied"
    assert "inner" not in out and "def other(self):" in out
    ns = {}
    exec(compile(out, "x", "exec"), ns)
    assert ns["A"].get_network_ifaces() == ["eth0"]
    out2, ch2 = apply_rules(out, [rule])
    assert ch2[0].status == "already" and out2 == out


def test_syntax_guard(tmp_path, capsys):
    p = tmp_path / "install_vm.py"
    p.write_text("def f():\n    return 1\n", encoding="utf-8")
    rules = tmp_path / "r.json"
    rules.write_text(json.dumps([{"id": "bad", "kind": "replace_function", "description": "x",
                                  "function": "f", "replacement": ["def f(:", "    pass"]}]), encoding="utf-8")
    assert main([str(p), "--rules", str(rules)]) == 2
    assert "문법 오류" in capsys.readouterr().err
    assert p.read_text(encoding="utf-8") == "def f():\n    return 1\n"


def test_rules_file_override(tmp_path, script):
    rules = tmp_path / "r.json"
    rules.write_text(json.dumps({"rules": [{
        "id": "network-ifaces", "kind": "replace_function", "description": "현장 교체 코드",
        "function": "get_network_ifaces", "os": "rocky",
        "replacement": ["def get_network_ifaces():", "    return ['ens3']"]}]}), encoding="utf-8")
    assert len(load_rules_file(rules)) == 1
    assert main([str(script), "--rules", str(rules), "--only", "network-ifaces", "--os", "rocky"]) == 0
    text = script.read_text(encoding="utf-8")
    assert "return ['ens3']" in text and "setSessionsTimeout(30)\n" in text


def test_list_rules(capsys):
    assert main(["--list-rules"]) == 0
    out = capsys.readouterr().out
    assert "network-ifaces" in out and "version=10.3" in out


def test_unified_cli(script):
    from pbx_ops.cli import main as top

    assert top(["vmpatch", str(script), "--dry-run"] + ARGS) == 0


def test_manual_code_and_import_added(script, monkeypatch):
    assert main([str(script)]) == 0  # CM: 옵션 없이 network-ifaces 만
    text = script.read_text(encoding="utf-8")
    assert "    ifaces = [iface for iface in os.listdir('/sys/class/net') if iface != 'lo']\n" in text
    assert "Get a list of active network interfaces (excluding loopback)" in text
    assert "import os  # pbx-ops" in text  # 가상 샘플엔 import os 가 없음 → 추가
    assert text.index("import os") < text.index("def get_network_ifaces")
    assert "setSessionsTimeout(30)\n" in text  # SMGR 규칙은 적용 안 됨
    ns = {"__name__": "x"}
    exec(compile(text, "install_vm.py", "exec"), ns)
    # /sys/class/net 은 리눅스에만 있음 → 윈도우 CI 에서도 돌도록 listdir 대체
    monkeypatch.setattr(ns["os"], "listdir", lambda path: ["eth0", "lo", "eth1"])
    assert ns["get_network_ifaces"]() == ["eth0", "eth1"]


def test_import_not_duplicated(tmp_path):
    p = tmp_path / "install_vm.py"
    p.write_text("import os, sys\n\n\ndef get_network_ifaces():\n    return []\n", encoding="utf-8")
    assert main([str(p)]) == 0
    assert p.read_text(encoding="utf-8").count("import os") == 1
