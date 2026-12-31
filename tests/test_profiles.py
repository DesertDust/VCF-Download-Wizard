import json
import os
import stat

import pytest

from app.profiles import ProfileStore, profile_id


@pytest.fixture()
def store(tmp_path):
    return ProfileStore(str(tmp_path / "data"))


def test_profile_id_is_normalised():
    assert profile_id("10.0.0.5", 22, "Ubuntu") == "ubuntu@10.0.0.5:22"


def test_remember_connection_and_settings_survive_restart(tmp_path):
    s1 = ProfileStore(str(tmp_path / "data"))
    pid = s1.remember_connection("10.0.0.5", 22, "ubuntu", "SHA256:abc")
    s1.update_settings(pid, {"tool_folder": "/opt/vcfdt", "depot_store": "/var/www/vcf-depot", "ceip": "DISABLE"})
    s1.set_ui(pid, {"downloads": {"sku": "VCF", "vcf-version": "9.1.0"}})
    s2 = ProfileStore(str(tmp_path / "data"))                       # simulates a pod restart
    p = s2.get(pid)
    assert p["fingerprint"] == "SHA256:abc"
    assert p["settings"]["depot_store"] == "/var/www/vcf-depot"
    assert p["ui"]["downloads"]["vcf-version"] == "9.1.0"
    assert s2.last()["id"] == pid


def test_activation_code_is_encrypted_at_rest(tmp_path):
    s1 = ProfileStore(str(tmp_path / "data"))
    pid = s1.remember_connection("h", 22, "u", "fp")
    s1.set_secret(pid, "activation", "MY-SECRET-ACTIVATION-CODE")
    raw = (tmp_path / "data" / "profiles.json").read_text()
    assert "MY-SECRET-ACTIVATION-CODE" not in raw
    assert ProfileStore(str(tmp_path / "data")).get_secret(pid) == ("activation", "MY-SECRET-ACTIVATION-CODE")


def test_files_are_private(tmp_path):
    s = ProfileStore(str(tmp_path / "data"))
    s.set_secret(s.remember_connection("h", 22, "u", "fp"), "activation", "X")
    for f in ("profiles.json", "secret.key"):
        assert stat.S_IMODE(os.stat(tmp_path / "data" / f).st_mode) == 0o600


def test_key_from_env_is_used_and_wrong_key_cannot_decrypt(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("VCFW_SECRET_KEY", Fernet.generate_key().decode())
    s1 = ProfileStore(str(tmp_path / "data"))
    pid = s1.remember_connection("h", 22, "u", "fp")
    s1.set_secret(pid, "activation", "CODE")
    assert not (tmp_path / "data" / "secret.key").exists()
    monkeypatch.setenv("VCFW_SECRET_KEY", Fernet.generate_key().decode())
    assert ProfileStore(str(tmp_path / "data")).get_secret(pid) is None     # unreadable -> treated as not saved


def test_clear_secret_and_delete_profile(store):
    pid = store.remember_connection("h", 22, "u", "fp")
    store.set_secret(pid, "token", "T")
    store.clear_secret(pid)
    assert store.get_secret(pid) is None
    store.delete(pid)
    assert store.get(pid) is None and store.last() is None


def test_public_listing_never_contains_secrets(store):
    pid = store.remember_connection("h", 22, "u", "fp")
    store.set_secret(pid, "activation", "TOPSECRET")
    pub = store.list_public()
    assert pub[0]["has_credential"] is True
    assert "TOPSECRET" not in json.dumps(pub) and "secret" not in pub[0]


def test_only_known_settings_keys_and_small_ui_state(store):
    pid = store.remember_connection("h", 22, "u", "fp")
    store.update_settings(pid, {"tool_folder": "/x", "evil": "y"})
    assert "evil" not in store.get(pid)["settings"]
    with pytest.raises(ValueError):
        store.set_ui(pid, {"big": "x" * 70000})


def test_unwritable_dir_falls_back_to_memory(tmp_path):
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o500)
    try:
        s = ProfileStore(str(ro / "data"))
        pid = s.remember_connection("h", 22, "u", "fp")
        assert s.get(pid)["host"] == "h" and s.persistent is False
    finally:
        ro.chmod(0o700)
