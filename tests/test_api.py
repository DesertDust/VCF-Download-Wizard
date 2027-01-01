import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.remote import LocalRemote

FAKE_ROOT = Path(__file__).parent / "fake_vcfdt" / "vcf-download-tool-9.1.1.0200.25801073"
H = {"X-Wizard": "1"}


@pytest.fixture()
def client(tmp_path):
    with make_client(tmp_path) as c:
        yield c


def make_client(tmp_path):
    """Fresh app instance; reusing tmp_path keeps the same server-side data dir (= a pod restart)."""
    def factory(**kw):
        assert kw["password"] == "pw"  # credentials reach the factory once...
        return LocalRemote(home=str(tmp_path / "home"))
    app = create_app(remote_factory=factory, scan=lambda host, port: {"type": "ssh-ed25519",
                                                                       "fingerprint": "SHA256:abc"},
                     data_dir=str(tmp_path / "data"))
    return TestClient(app)


def login(c):
    r = c.post("/api/session", json={"host": "10.0.0.5", "port": 22, "username": "ubuntu", "password": "pw",
                                      "fingerprint": "SHA256:abc"}, headers=H)
    assert r.status_code == 200, r.text
    return r


def test_health_and_meta(client):
    assert client.get("/api/health").json()["status"] == "ok"
    meta = client.get("/api/meta").json()
    assert meta["name"] == "VCF Download Wizard"
    assert "binaries" in meta["catalog"]


def test_index_is_branded(client):
    html = client.get("/").text
    assert "VCF Download Wizard" in html and "ictbit" in html.lower()


def test_post_without_csrf_header_rejected(client):
    r = client.post("/api/session", json={"host": "x", "username": "u", "password": "pw"})
    assert r.status_code == 403


def test_requires_session(client):
    assert client.get("/api/session").status_code == 401
    assert client.post("/api/tool/locate", json={"folder": "/x"}, headers=H).status_code == 401


def test_scan_host_key(client):
    r = client.post("/api/ssh/scan", json={"host": "10.0.0.5", "port": 22}, headers=H)
    assert r.json()["fingerprint"] == "SHA256:abc"


def test_mkdir_creates_folder_and_browse_lists_it(client, tmp_path):
    login(client)
    parent = tmp_path / "home"
    r = client.post("/api/fs/mkdir", json={"parent": str(parent), "name": "vcf depot-1"}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["path"] == f"{parent}/vcf depot-1"
    assert (parent / "vcf depot-1").is_dir()
    assert "vcf depot-1/" in client.get("/api/tool/browse", params={"path": str(parent)}).json()["entries"]


def test_mkdir_existing_folder_is_a_clear_error(client, tmp_path):
    login(client)
    (tmp_path / "home" / "dup").mkdir(parents=True)
    r = client.post("/api/fs/mkdir", json={"parent": str(tmp_path / "home"), "name": "dup"}, headers=H)
    assert r.status_code == 409
    assert "exists" in r.json()["detail"]


@pytest.mark.parametrize("name", ["", ".", "..", "a/b", "../x", "x\ny", "-rf", "a" * 256])
def test_mkdir_rejects_bad_names(client, tmp_path, name):
    login(client)
    r = client.post("/api/fs/mkdir", json={"parent": str(tmp_path / "home"), "name": name}, headers=H)
    assert r.status_code == 400
    assert not any(p.name not in ("home", ".vcf-wizard") for p in (tmp_path / "home").iterdir())


def test_mkdir_requires_absolute_parent_and_session(client):
    assert client.post("/api/fs/mkdir", json={"parent": "/tmp", "name": "x"}, headers=H).status_code == 401
    login(client)
    assert client.post("/api/fs/mkdir", json={"parent": "relative", "name": "x"}, headers=H).status_code == 400


def test_login_requires_host_key_fingerprint(client):
    r = client.post("/api/session", json={"host": "10.0.0.5", "username": "ubuntu", "password": "pw"}, headers=H)
    assert r.status_code == 400
    assert "fingerprint" in r.json()["detail"].lower()


def test_full_flow(client, tmp_path):
    r = login(client)
    assert "pw" not in r.text
    assert "httponly" in r.headers["set-cookie"].lower()
    assert "samesite=strict" in r.headers["set-cookie"].lower()

    r = client.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["tool"]["version"] == "9.1.1.0200.25801073"

    r = client.post("/api/auth/depot-id", headers=H)
    assert r.json()["depot_id"] == "4f0c2a9e-7d3b-4b8f-9a61-2c5e8d1f0b77"

    r = client.post("/api/auth/credentials", json={"kind": "activation", "value": "GOOD-CODE"}, headers=H)
    assert r.status_code == 200
    s = client.get("/api/session").json()
    assert s["credential"] == {"set": True, "kind": "activation", "remembered": True}
    assert "GOOD-CODE" not in str(s)

    r = client.post("/api/run", json={"command": "binaries list", "values": {"sku": "VCF"}}, headers=H)
    body = r.json()
    assert r.status_code == 200, body
    assert body["rc"] == 0
    assert [row["Component"] for row in body["table"]["rows"]] == ["VCENTER", "NSX_T_MANAGER"]
    assert "GOOD-CODE" not in r.text

    store = tmp_path / "depot"
    r = client.put("/api/settings", json={"depot_store": str(store)}, headers=H)
    assert r.status_code == 200
    r = client.post("/api/downloads/start", json={"kind": "binaries", "ids": [
        "0b1c6f3e-1111-4c1d-9f00-aaaaaaaaaaaa"]}, headers=H)
    assert r.status_code == 200, r.text
    jid = r.json()["job_id"]
    for _ in range(100):
        st = client.get(f"/api/jobs/{jid}").json()
        if st["state"] not in ("running", "starting"):
            break
        time.sleep(0.1)
    assert st["state"] == "succeeded", st
    log = client.get(f"/api/jobs/{jid}/log?offset=0").json()
    assert "--id 0b1c6f3e-1111-4c1d-9f00-aaaaaaaaaaaa" in log["data"]
    assert "Download completed" in log["data"]
    assert client.get("/api/jobs").json()["jobs"][0]["id"] == jid
    usage = client.get("/api/depot/usage").json()
    assert usage["exists"] is True

    assert client.delete("/api/session", headers=H).status_code == 200
    assert client.get("/api/session").status_code == 401


def test_bad_values_give_400(client):
    login(client)
    client.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H)
    r = client.post("/api/run", json={"command": "binaries list", "values": {"sku": "NOPE"}}, headers=H)
    assert r.status_code == 400
    r = client.post("/api/run", json={"command": "no such", "values": {}}, headers=H)
    assert r.status_code == 404


def test_esx_requires_activation_code_not_token(client):
    login(client)
    client.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H)
    client.post("/api/auth/credentials", json={"kind": "token", "value": "GOOD-CODE"}, headers=H)
    r = client.post("/api/run", json={"command": "esx metadata", "values": {"depot-store": "/tmp/x"}}, headers=H)
    assert r.status_code == 400
    assert "activation code" in r.json()["detail"].lower()


def test_live_help_and_raw_run(client):
    login(client)
    client.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H)
    h = client.get("/api/tool/help", params={"cmd": "binaries list"}).json()
    assert any(o["name"] == "brand-new-option" for o in h["options"])
    r = client.post("/api/run-raw", json={"path": ["binaries", "list"], "values": {"help": True}}, headers=H)
    assert r.status_code == 200


def test_raw_run_autofills_session_activation_code(client):
    login(client)
    client.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H)
    client.post("/api/auth/credentials", json={"kind": "activation", "value": "GOOD-CODE"}, headers=H)
    r = client.post("/api/run-raw", json={"path": ["binaries", "list"], "values": {"sku": "VCF"}}, headers=H)
    assert r.status_code == 200
    assert r.json()["rc"] == 0, r.json()["output"]
    assert "GOOD-CODE" not in r.text


def test_releases_are_read_from_the_plain_version_lines(client):
    login(client)
    client.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H)
    client.post("/api/auth/credentials", json={"kind": "activation", "value": "GOOD-CODE"}, headers=H)
    r = client.get("/api/releases").json()
    assert r["versions"] == ["9.1.2.0", "9.1.1.0", "9.0.1.0"]
    assert client.get("/api/releases").json()["cached"] is True


def test_repo_setup_as_sh_is_prefilled_and_has_no_secrets(client):
    login(client)
    body = {"server_name": "depot.lab.local", "ip": "10.0.0.5", "web_root": "/srv/depot", "mode": "https-basic",
            "username": "vcf", "zip_path": "/data/vcf-depot.zip", "basic_password": "TopSecret1", "dry_run": True}
    r = client.post("/api/repo/script", json=body, headers=H)
    assert r.status_code == 200 and "setup-offline-depot.sh" in r.headers["content-disposition"]
    assert "\nSERVER_NAME=depot.lab.local\n" in r.text and "\nZIP=/data/vcf-depot.zip\n" in r.text
    assert "TopSecret1" not in r.text
    assert client.post("/api/repo/script", json={**body, "ip": "nope"}, headers=H).status_code == 400


def test_export_with_tool_needs_the_tool_and_only_setup_scripts_are_downloadable(client, tmp_path):
    login(client)
    r = client.post("/api/export/start", json={"source": "/var/www/html", "dest": str(tmp_path / "x.zip"),
                                               "include_tool": True}, headers=H)
    assert r.status_code == 400 and "Download Tool" in r.json()["detail"]
    assert client.get("/api/fs/download", params={"path": "/etc/shadow.sh"}).status_code == 400
    sh = tmp_path / "x-setup.sh"
    sh.write_text("#!/bin/bash\necho hi\n")
    r = client.get("/api/fs/download", params={"path": str(sh)})
    assert r.status_code == 200 and r.text.startswith("#!/bin/bash")


def test_depot_web_preview(client):
    login(client)
    r = client.post("/api/depot-web/preview", json={"server_name": "depot.lab", "ip": "10.0.0.5",
                                                     "depot_root": "/var/www/vcf-depot", "mode": "https-basic",
                                                     "username": "vcf"}, headers=H)
    assert r.status_code == 200, r.text
    assert "auth_basic_user_file" in r.json()["nginx_conf"]


# ---------------------------------------------------------------- server-side memory (profiles)
def test_last_connection_is_remembered_without_secrets(client):
    assert client.get("/api/profiles/last").json() == {"profile": None}
    login(client)
    p = client.get("/api/profiles/last").json()["profile"]
    assert (p["host"], p["port"], p["username"], p["fingerprint"]) == ("10.0.0.5", 22, "ubuntu", "SHA256:abc")
    assert "pw" not in client.get("/api/profiles/last").text


def test_everything_survives_a_restart_except_the_vm_password(tmp_path):
    with make_client(tmp_path) as c:
        login(c)
        assert c.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H).status_code == 200
        c.put("/api/settings", json={"depot_store": str(tmp_path / "depot"), "ceip": "DISABLE"}, headers=H)
        c.post("/api/auth/credentials", json={"kind": "activation", "value": "GOOD-CODE", "remember": True},
               headers=H)
        c.put("/api/ui-state", json={"downloads": {"sku": "VCF", "vcf-version": "9.1.0"}}, headers=H)
    assert "GOOD-CODE" not in (tmp_path / "data" / "profiles.json").read_text()
    with make_client(tmp_path) as c2:                     # pod restart: new process, same data volume
        assert c2.get("/api/session").status_code == 401  # must still log in (password not stored)
        s = login(c2).json()
        assert s["tool"]["version"] == "9.1.1.0200.25801073"          # tool folder restored
        assert s["settings"]["depot_store"] == str(tmp_path / "depot")
        assert s["credential"] == {"set": True, "kind": "activation", "remembered": True}
        assert s["ui"]["downloads"]["vcf-version"] == "9.1.0"
        r = c2.post("/api/run", json={"command": "binaries list", "values": {"sku": "VCF"}}, headers=H)
        assert r.json()["rc"] == 0, r.json()["output"]               # saved code is used


def test_credential_not_remembered_when_opted_out_and_forget_clears_it(tmp_path):
    with make_client(tmp_path) as c:
        login(c)
        c.post("/api/auth/credentials", json={"kind": "activation", "value": "GOOD-CODE", "remember": False},
               headers=H)
    with make_client(tmp_path) as c:
        assert login(c).json()["credential"]["set"] is False
        c.post("/api/auth/credentials", json={"kind": "activation", "value": "GOOD-CODE"}, headers=H)
        c.delete("/api/auth/credentials", headers=H)
    with make_client(tmp_path) as c:
        assert login(c).json()["credential"]["set"] is False


def test_saved_code_is_bound_to_the_vm_user(tmp_path):
    with make_client(tmp_path) as c:
        login(c)
        c.post("/api/auth/credentials", json={"kind": "activation", "value": "GOOD-CODE"}, headers=H)
    with make_client(tmp_path) as c:
        r = c.post("/api/session", json={"host": "10.0.0.5", "port": 22, "username": "someoneelse", "password": "pw",
                                         "fingerprint": "SHA256:abc"}, headers=H)
        assert r.json()["credential"]["set"] is False


def test_forget_profile(client):
    login(client)
    assert client.delete("/api/profiles/ubuntu@10.0.0.5:22", headers=H).status_code == 200
    assert client.get("/api/profiles/last").json() == {"profile": None}


def test_ceip_choice_is_applied_after_restart(tmp_path):
    with make_client(tmp_path) as c:
        login(c)
        c.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H)
        c.put("/api/settings", json={"ceip": "ENABLE"}, headers=H)
    flag = FAKE_ROOT / "conf" / "telemetry" / "telemetry.flag"
    assert not flag.exists()
    with make_client(tmp_path) as c:
        login(c)
        c.post("/api/auth/depot-id", headers=H)
    assert "=ENABLE" in flag.read_text()


def test_friendly_hint_for_bad_activation_code(client):
    login(client)
    client.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H)
    client.post("/api/auth/credentials", json={"kind": "activation", "value": "WRONG"}, headers=H)
    r = client.post("/api/auth/verify", headers=H).json()
    assert r["ok"] is False
    assert "activation code" in r["hint"]["title"].lower()


def test_failed_job_status_carries_a_hint(client):
    import time as _t
    login(client)
    client.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H)
    client.post("/api/auth/credentials", json={"kind": "activation", "value": "WRONG"}, headers=H)
    client.put("/api/settings", json={"depot_store": "/tmp/vcfw-test-depot"}, headers=H)
    jid = client.post("/api/downloads/start", json={"kind": "binaries", "ids": ["abc"]}, headers=H).json()["job_id"]
    for _ in range(100):
        st = client.get(f"/api/jobs/{jid}").json()
        if st["state"] not in ("running", "starting"):
            break
        _t.sleep(0.1)
    assert st["state"] == "failed"
    assert "activation code" in st["hint"]["title"].lower()


def test_tool_logs_found_in_real_tool_layout(client):
    """vcf-download-tool 9.1.2 writes <root>/log/vdt.log (not logs/)."""
    login(client)
    client.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H)
    (FAKE_ROOT / "log").mkdir()
    (FAKE_ROOT / "log" / "vdt.log").write_text("line1\nWriting to console: Version: 9.1.2\n")
    r = client.get("/api/tool/logs").json()
    assert "vdt.log" in r["files"] and r["name"] == "vdt.log"
    assert "Version: 9.1.2" in r["data"]


# ------------------------------------------------------------------ v1.2: servers, batch, inventory, export, repo
VC_ID = "0b1c6f3e-1111-4c1d-9f00-aaaaaaaaaaaa"


def ready_for_downloads(client, tmp_path):
    login(client)
    client.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H)
    client.post("/api/auth/credentials", json={"kind": "activation", "value": "GOOD-CODE"}, headers=H)
    store = tmp_path / "html"
    assert client.post("/api/depot/create", json={"path": str(store)}, headers=H).status_code == 200
    return store


def wait_job(client, jid, timeout=30):
    import time as _t
    end = _t.time() + timeout
    while _t.time() < end:
        st = client.get(f"/api/jobs/{jid}").json()
        if st["state"] not in ("running", "starting"):
            return st
        _t.sleep(0.1)
    raise AssertionError("job did not finish")


def test_saved_servers_list_label_and_forget(client):
    login(client)
    pid = "ubuntu@10.0.0.5:22"
    r = client.put(f"/api/profiles/{pid}/label", json={"label": "Online download VM"}, headers=H)
    assert r.status_code == 200
    servers = client.get("/api/profiles").json()["profiles"]
    assert servers[0]["id"] == pid and servers[0]["label"] == "Online download VM"
    assert client.put(f"/api/profiles/{pid}/label", json={"label": "x" * 200}, headers=H).status_code == 422
    client.delete(f"/api/profiles/{pid}", headers=H)
    assert client.get("/api/profiles").json()["profiles"] == []


def test_batch_download_several_kinds_in_one_job(client, tmp_path):
    store = ready_for_downloads(client, tmp_path)
    r = client.post("/api/downloads/batch", json={"items": [
        {"type": "binaries", "ids": [VC_ID]}, {"type": "metadata"}]}, headers=H)
    assert r.status_code == 200, r.text
    st = wait_job(client, r.json()["job_id"])
    log = client.get(f"/api/jobs/{r.json()['job_id']}/log").json()["data"]
    assert st["state"] == "succeeded", log
    assert "Step 1 of 2" in log and "Step 2 of 2" in log and "GOOD-CODE" not in log
    assert (store / "PROD" / "metadata" / "productVersionCatalog.json").exists()


def test_batch_rejects_empty_or_bad_items(client, tmp_path):
    ready_for_downloads(client, tmp_path)
    assert client.post("/api/downloads/batch", json={"items": []}, headers=H).status_code == 400
    assert client.post("/api/downloads/batch", json={"items": [{"type": "binaries", "ids": ["a;rm -rf /"]}]},
                       headers=H).status_code == 400
    assert client.post("/api/downloads/batch", json={"items": [{"type": "nope"}]}, headers=H).status_code == 422


def test_inventory_shows_what_is_already_downloaded(client, tmp_path):
    ready_for_downloads(client, tmp_path)
    jid = client.post("/api/downloads/batch", json={"items": [{"type": "binaries", "ids": [VC_ID]}]},
                      headers=H).json()["job_id"]
    assert wait_job(client, jid)["state"] == "succeeded"
    inv = client.get("/api/depot/inventory").json()
    assert inv["exists"] is True
    vc = next(c for c in inv["components"] if c["name"] == "VCENTER")
    assert "VMware-VCSA-all-9.1.2.0100-26005978.iso" in vc["files"]
    assert VC_ID in inv["downloaded_ids"]
    assert inv["total_kb"] >= 0


def test_export_job_and_browser_download_of_the_zip(client, tmp_path):
    store = ready_for_downloads(client, tmp_path)
    (store / "PROD" / "COMP" / "X").mkdir(parents=True)
    (store / "PROD" / "COMP" / "X" / "a.bin").write_bytes(b"abc" * 1000)
    out = tmp_path / "exports" / "depot.zip"
    r = client.post("/api/export/start", json={"source": str(store), "dest": str(out), "include_apache": False},
                    headers=H)
    assert r.status_code == 200, r.text
    assert wait_job(client, r.json()["job_id"])["state"] == "succeeded"
    d = client.get("/api/fs/download", params={"path": str(out)})
    assert d.status_code == 200 and d.content[:2] == b"PK"
    assert "attachment" in d.headers["content-disposition"]
    assert client.get("/api/fs/download", params={"path": str(store / "PROD/COMP/X/a.bin")}).status_code == 400


def test_streamed_upload_of_an_export(client, tmp_path):
    login(client)
    dest = tmp_path / "incoming"
    dest.mkdir()
    r = client.put("/api/fs/upload-raw", params={"dir": str(dest), "name": "depot.zip"}, content=b"PK" + b"0" * 5000,
                   headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["path"] == str(dest / "depot.zip") and r.json()["bytes"] == 5002
    assert (dest / "depot.zip").stat().st_size == 5002
    assert client.put("/api/fs/upload-raw", params={"dir": str(dest), "name": "../x.zip"}, content=b"x",
                      headers=H).status_code == 400


def test_repo_dry_run_renders_the_apache_setup(client, tmp_path):
    login(client)
    body = {"server_name": "depot.lab.local", "ip": "10.0.0.9", "web_root": "/var/www/html", "mode": "https-basic",
            "username": "vcfdepot", "basic_password": "pw1", "zip_path": "/data/depot.zip", "dry_run": True}
    r = client.post("/api/repo/start", json=body, headers=H)
    assert r.status_code == 200, r.text
    assert "a2ensite vcf-depot" in r.json()["script"] and r.json()["url"] == "https://depot.lab.local"
    assert "pw1" not in r.json()["script"]
    body.update(basic_password=None)
    assert client.post("/api/repo/start", json=body, headers=H).status_code == 400
    body.update(basic_password="pw1", web_root="/etc")
    assert client.post("/api/repo/start", json=body, headers=H).status_code == 400


# ------------------------------------------------------------------ server storage
STORAGE_FIX = Path(__file__).parent / "fixtures" / "storage_vm_1tb_ext4.txt"


def test_storage_report_shows_free_and_growable_space(client, monkeypatch):
    from app import storage
    monkeypatch.setattr(storage, "gather_script", lambda paths=None, sudo=False: f"cat {STORAGE_FIX}")
    login(client)
    r = client.get("/api/system/storage")
    assert r.status_code == 200, r.text
    root = next(f for f in r.json()["filesystems"] if f["mount"] == "/")
    assert root["avail"] == 2756739072 and root["expandable"] > 998 * 1024 ** 3
    assert r.json()["disks"][0]["name"] == "sda"


def test_storage_expand_dry_run_and_validation(client, monkeypatch):
    from app import storage
    monkeypatch.setattr(storage, "gather_script", lambda paths=None, sudo=False: f"cat {STORAGE_FIX}")
    login(client)
    r = client.post("/api/system/storage/expand", json={"mount": "/", "dry_run": True}, headers=H)
    assert r.status_code == 200, r.text
    assert "growpart /dev/sda 2" in r.json()["script"] and "resize2fs /dev/sda2" in r.json()["script"]
    assert client.post("/api/system/storage/expand", json={"mount": "/boot/efi", "dry_run": True},
                       headers=H).status_code == 400          # nothing to grow into
    assert client.post("/api/system/storage/expand", json={"mount": "/nope", "dry_run": True},
                       headers=H).status_code == 404


def test_storage_report_runs_on_a_real_host(client):
    # LocalRemote = this machine, read-only commands; never offer a (fake) sudo password to the real host
    r = client.post("/api/session", json={"host": "10.0.0.5", "port": 22, "username": "ubuntu", "password": "pw",
                                          "fingerprint": "SHA256:abc", "use_password_for_sudo": False}, headers=H)
    assert r.status_code == 200
    r = client.get("/api/system/storage", params={"paths": "/tmp"})
    assert r.status_code == 200, r.text
    assert any(f["mount"] for f in r.json()["filesystems"])
    assert "/tmp" in r.json()["paths"]


# ------------------------------------------------------------------ depot inventory + cleanup
def _depot(tmp_path, files):
    store = tmp_path / "depot"
    now = time.time()
    for rel, age_days in files:
        f = store / "PROD" / "COMP" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x" * 1000)
        os.utime(f, (now - age_days * 86400, now - age_days * 86400))
    (store / "PROD" / "metadata").mkdir(parents=True, exist_ok=True)
    return store


def _ready(client, tmp_path, files):
    login(client)
    assert client.post("/api/tool/locate", json={"folder": str(FAKE_ROOT)}, headers=H).status_code == 200
    client.post("/api/auth/credentials", json={"kind": "activation", "value": "GOOD-CODE"}, headers=H)
    store = _depot(tmp_path, files)
    assert client.put("/api/settings", json={"depot_store": str(store)}, headers=H).status_code == 200
    return store


FILES = [("VCENTER/VMware-VCSA-all-9.1.2.0100-26005978.iso", 30), ("VCENTER/VMware-VCSA-all-9.1.1.0.25700001.iso", 90),
         ("VCENTER/VMware-VCSA-all-9.1.0.0.25500001.iso", 200), ("NSX_T_MANAGER/nsx-unified-appliance-9.1.2.0.25929667.ova", 30)]


def test_packages_inventory_with_default_rules(client, tmp_path):
    _ready(client, tmp_path, FILES)
    r = client.get("/api/depot/packages")
    assert r.status_code == 200, r.text
    d = r.json()
    vc = next(c for c in d["components"] if c["name"] == "VCENTER")
    assert [p["action"] for p in vc["packages"]] == ["keep", "keep", "remove"]
    assert d["summary"]["remove_packages"] == 1 and d["rules"]["keep_versions"] == 2
    assert any(s["path"] == "PROD/metadata" for s in d["sections"])


def test_cleanup_rules_validated_and_remembered(client, tmp_path):
    _ready(client, tmp_path, FILES)
    bad = client.put("/api/depot/cleanup/rules", json={"keep_versions": 0}, headers=H)
    assert bad.status_code == 422
    bad = client.put("/api/depot/cleanup/rules", json={"protect_releases": ["9.1; rm -rf /"]}, headers=H)
    assert bad.status_code == 422
    r = client.put("/api/depot/cleanup/rules", json={"keep_versions": 1, "min_age_days": 0,
                                                     "pinned": ["VCENTER|25500001"]}, headers=H)
    assert r.status_code == 200, r.text
    vc = next(c for c in client.get("/api/depot/packages").json()["components"] if c["name"] == "VCENTER")
    assert [p["action"] for p in vc["packages"]] == ["keep", "remove", "keep"]
    assert client.get("/api/session").json()["settings"]["cleanup"]["keep_versions"] == 1


def test_list_runs_teach_bundle_ids_and_release_protection(client, tmp_path):
    _ready(client, tmp_path, FILES)
    r = client.post("/api/depot/cleanup/releases", json={"releases": ["9.1.2"]}, headers=H)
    assert r.status_code == 200, r.text
    assert "VCENTER|26005978" in r.json()["boms"]["9.1.2"]
    d = client.get("/api/depot/packages").json()
    vc = next(c for c in d["components"] if c["name"] == "VCENTER")
    assert vc["packages"][0]["bundle_id"] == "0b1c6f3e-1111-4c1d-9f00-aaaaaaaaaaaa"
    assert "VCF 9.1.2" in vc["packages"][0]["reason"] or "newest" in vc["packages"][0]["reason"]
    assert d["rules"]["protect_releases"] == ["9.1.2"]


def test_cleanup_job_removes_selected_packages(client, tmp_path):
    store = _ready(client, tmp_path, FILES)
    client.post("/api/run", json={"command": "binaries list", "values": {"sku": "VCF"}}, headers=H)   # learns ids
    keys = ["VCENTER|26005978", "VCENTER|25500001"]
    r = client.post("/api/depot/cleanup/start", json={"keys": keys}, headers=H)
    assert r.status_code == 200, r.text
    jid = r.json()["job_id"]
    for _ in range(100):
        st = client.get(f"/api/jobs/{jid}").json()
        if st["state"] not in ("running", "starting"):
            break
        time.sleep(0.1)
    log = client.get(f"/api/jobs/{jid}/log").json()["data"]
    assert st["state"] == "succeeded", log
    left = sorted(p.name for p in (store / "PROD" / "COMP").rglob("*") if p.is_file())
    assert left == ["VMware-VCSA-all-9.1.1.0.25700001.iso", "nsx-unified-appliance-9.1.2.0.25929667.ova"]
    calls = list(tmp_path.rglob("cleanup-calls.log"))
    assert calls
    assert any("--id=0b1c6f3e-1111-4c1d-9f00-aaaaaaaaaaaa" in p.read_text() for p in calls)
    assert "Freed" in log


def test_cleanup_rejects_unknown_keys(client, tmp_path):
    _ready(client, tmp_path, FILES)
    assert client.post("/api/depot/cleanup/start", json={"keys": ["VCENTER|1234567"]}, headers=H).status_code == 400
    assert client.post("/api/depot/cleanup/start", json={"keys": []}, headers=H).status_code == 422


# ------------------------------------------------------------------ download size + transfer progress
def test_batch_records_expected_size_and_transfer_reports_bytes(client, tmp_path):
    store = _ready(client, tmp_path, [("VCENTER/VMware-VCSA-all-9.1.0.0.25500001.iso", 200)])
    r = client.post("/api/downloads/batch", json={"items": [{"type": "binaries", "ids": [
        "0b1c6f3e-1111-4c1d-9f00-aaaaaaaaaaaa"]}], "expected_bytes": 13421772800}, headers=H)
    assert r.status_code == 200, r.text
    jid = r.json()["job_id"]
    (store / "PROD" / "COMP" / "VCENTER" / "growing.part").write_bytes(b"x" * 300_000)   # download in flight
    t = client.get(f"/api/jobs/{jid}/transfer")
    assert t.status_code == 200, t.text
    d = t.json()
    assert d["expected_bytes"] == 13421772800
    assert d["done_bytes"] >= 290_000                     # folder growth since the job started
    assert d["free_bytes"] > 0 and d["store"] == str(store)


def test_transfer_for_job_without_size_info(client, tmp_path):
    _ready(client, tmp_path, [])
    jid = client.post("/api/downloads/batch", json={"items": [{"type": "metadata"}]}, headers=H).json()["job_id"]
    d = client.get(f"/api/jobs/{jid}/transfer").json()
    assert d["expected_bytes"] is None and d["done_bytes"] >= 0


def test_expected_bytes_must_be_sane(client, tmp_path):
    _ready(client, tmp_path, [])
    r = client.post("/api/downloads/batch", json={"items": [{"type": "metadata"}], "expected_bytes": -5}, headers=H)
    assert r.status_code == 422


def test_licensing_missing_is_reported_per_package_and_not_as_an_error(client, tmp_path):
    """Broadcom refuses one package (403): ESX/metadata still run, the job is done, the package is shown as
    Licensing Missing - on the job and on the next 'choose downloads' list (not downloaded, not preselected)."""
    store = ready_for_downloads(client, tmp_path)
    nolic = "dead0403-0000-4000-8000-000000000403"
    r = client.post("/api/downloads/batch", json={"items": [
        {"type": "artifacts", "ids": [nolic]}, {"type": "binaries", "ids": [VC_ID]}, {"type": "metadata"}]}, headers=H)
    assert r.status_code == 200, r.text
    wait_job(client, r.json()["job_id"])
    st = client.get(f"/api/jobs/{r.json()['job_id']}").json()
    assert st["state"] == "succeeded" and st["done_with_notes"] is True and "hint" not in st
    assert [(p["id"], p["name"]) for p in st["licensing_missing"]] == [(nolic, "VMware Data Services Manager")]
    assert (store / "PROD" / "metadata" / "productVersionCatalog.json").exists()
    inv = client.get("/api/depot/inventory").json()
    assert inv["unlicensed_ids"] == [nolic]
    assert nolic not in inv["downloaded_ids"] and VC_ID in inv["downloaded_ids"]


def test_packages_downloaded_by_a_failed_job_count_as_downloaded(client, tmp_path):
    ready_for_downloads(client, tmp_path)
    nolic = "dead0403-0000-4000-8000-000000000403"
    jid = client.post("/api/downloads/batch", json={"items": [{"type": "artifacts", "ids": [nolic, VC_ID]}]},
                      headers=H).json()["job_id"]
    wait_job(client, jid)
    st = client.get(f"/api/jobs/{jid}").json()
    assert st["done_with_notes"] is True
    inv = client.get("/api/depot/inventory").json()
    assert nolic in inv["unlicensed_ids"] and nolic not in inv["downloaded_ids"]


def test_solutions_catalog(client):
    cat = client.get("/api/solutions").json()
    assert {s["key"] for s in cat["solutions"]} >= {"platform", "kubernetes", "vkr", "private_ai", "dsm", "avi", "other"}
    assert [li["key"] for li in cat["licences"] if li["base"]] == ["vcf", "vvf"]
    assert cat["components"]["NSX_ALB"] == {"solution": "avi", "licence": "avi"}
