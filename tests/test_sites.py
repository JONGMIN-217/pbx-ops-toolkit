"""화면용 사이트 목록 저장 (점검 PC 사용자 폴더, 비밀번호 없음)."""

import pytest

from pbx_ops.collect import sites
from pbx_ops.collect.config import ConfigError


def _form(**kw):
    f = sites.SiteForm(name="site-a", host="192.0.2.10", username="inspector")
    for k, v in kw.items():
        setattr(f, k, v)
    return f


def test_save_list_load_roundtrip(tmp_path):
    p = sites.save(_form(), tmp_path)
    assert p == tmp_path / "site-a.ini"
    assert list(sites.list_sites(tmp_path)) == ["site-a"]
    cfg = sites.load("site-a", tmp_path)
    assert cfg.host == "192.0.2.10" and cfg.port == 5022 and cfg.terminal == "sunt"
    assert cfg.sat_commands == sites.DEFAULT_SAT and cfg.shell_commands == sites.DEFAULT_SHELL
    assert "password" not in p.read_text(encoding="utf-8").lower()
    assert sites.SiteForm.from_config(cfg).sat_commands == sites.DEFAULT_SAT
    assert cfg.cycle == "monthly"


def test_cycle_saved(tmp_path):
    sites.save(_form(cycle="quarterly"), tmp_path)
    cfg = sites.load("site-a", tmp_path)
    assert cfg.cycle == "quarterly" and sites.SiteForm.from_config(cfg).cycle == "quarterly"


def test_change_command_refused(tmp_path):
    with pytest.raises(ConfigError, match="busyout"):
        sites.save(_form(sat_commands=["list station", "busyout station 5001"]), tmp_path)
    assert sites.list_sites(tmp_path) == {}


@pytest.mark.parametrize("kw,msg", [
    ({"name": "고객 사이트"}, "영문"),
    ({"port": "abc"}, "숫자"),
    ({"host": "192.0.2.1; rm"}, "공백"),
    ({"username": ""}, "username"),
])
def test_validation_messages(tmp_path, kw, msg):
    with pytest.raises(ConfigError, match=msg):
        sites.save(_form(**kw), tmp_path)


def test_rename_and_duplicate_and_delete(tmp_path):
    sites.save(_form(), tmp_path)
    sites.save(_form(name="site-b"), tmp_path)
    with pytest.raises(ConfigError, match="이미 있습니다"):
        sites.save(_form(name="site-b"), tmp_path, old_name="site-a")
    sites.save(_form(name="site-c"), tmp_path, old_name="site-a")
    assert list(sites.list_sites(tmp_path)) == ["site-b", "site-c"]
    sites.delete("site-b", tmp_path)
    assert list(sites.list_sites(tmp_path)) == ["site-c"]


def test_default_dir_uses_appdata(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert sites.default_dir() == tmp_path / "pbx-ops" / "sites"
