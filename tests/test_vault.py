"""비밀번호 저장. 실제 윈도우 암호화는 윈도우(CI)에서만 시험한다."""

import sys

import pytest

from pbx_ops.collect import sites, vault

windows = pytest.mark.skipif(sys.platform != "win32", reason="윈도우 전용")
SECRETS = {"": ("cm-비밀", "739154"), "aes1": ("aes-pw", "")}


@windows
def test_round_trip_is_encrypted(tmp_path):
    ini = tmp_path / "lab.ini"
    vault.save(ini, SECRETS)
    raw = vault.path_for(ini).read_bytes()
    assert b"aes-pw" not in raw and b"739154" not in raw
    assert vault.load(ini) == SECRETS
    vault.path_for(ini).write_bytes(raw[:-5])
    with pytest.raises(vault.VaultError):
        vault.load(ini)


def test_empty_removes_file_and_rename_deletes_old(tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "protect", lambda b: b[::-1])
    form = sites.SiteForm(name="a", host="h", username="u")
    ini = sites.save(form, tmp_path)
    vault.save(ini, SECRETS)
    form.name = "b"
    sites.save(form, tmp_path, old_name="a")
    assert [p.name for p in tmp_path.iterdir()] == ["b.ini"]
    vault.save(ini, SECRETS)
    vault.save(ini, {"": ("", "")})
    assert not vault.path_for(ini).exists() and vault.load(ini) == {}


@pytest.mark.skipif(sys.platform == "win32", reason="윈도우가 아닐 때")
def test_never_writes_plain_text_elsewhere(tmp_path):
    with pytest.raises(vault.VaultError):
        vault.save(tmp_path / "a.ini", SECRETS)
    assert list(tmp_path.iterdir()) == []
