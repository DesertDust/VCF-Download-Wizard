import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.remote import LocalRemote

FAKE_ROOT = Path(__file__).parent / "fake_vcfdt" / "vcf-download-tool-9.1.1.0200.25801073"
H = {"X-Wizzard": "1"}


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
    assert meta["name"] == "VCF Download Wizzard"
    assert "binaries" in meta["catalog"]


def test_index_is_branded(client):
    html = client.get("/").text
    assert "VCF Download Wizzard" in html and "ictbit" in html.lower()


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
    assert not any(p.name not in ("home", ".vcf-wizzard") for p in (tmp_path / "home").iterdir())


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
