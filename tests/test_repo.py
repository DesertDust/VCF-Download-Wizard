"""Export a depot folder to a zip, import it on an air-gapped Apache server, and run generic script jobs."""
import json
import re
import time
import zipfile
from pathlib import Path

import pytest

from app import repo
from app.remote import LocalRemote
from app.tool import ToolService
from app.vcfdt.builder import build_command
from app.vcfdt.catalog import get_command

FAKE_ROOT = Path(__file__).parent / "fake_vcfdt" / "vcf-download-tool-9.1.1.0200.25801073"


@pytest.fixture()
def svc(tmp_path):
    s = ToolService(LocalRemote(home=str(tmp_path / "home")))
    s.locate(str(FAKE_ROOT))
    return s


def wait(svc, jid, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        st = svc.job_status(jid)
        if st["state"] not in ("running", "starting"):
            return st
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def log(svc, jid):
    return svc.job_log(jid)["data"]


def make_depot(root: Path):
    (root / "PROD" / "COMP" / "VCENTER").mkdir(parents=True)
    (root / "PROD" / "COMP" / "VCENTER" / "VMware-VCSA-all-9.1.2.0100-26005978.iso").write_bytes(b"x" * 5000)
    (root / "PROD" / "metadata" / "manifest").mkdir(parents=True)
    (root / "PROD" / "metadata" / "manifest" / "v1.json").write_text("{}")
    (root / "PROD" / "vsan" / "hcl").mkdir(parents=True)
    (root / "PROD" / "vsan" / "hcl" / "all.json").write_text("[]")


# ------------------------------------------------------------------ script jobs
def test_script_job_runs_without_a_tool(tmp_path):
    s = ToolService(LocalRemote(home=str(tmp_path / "home")))       # no locate(): not a tool job
    jid = s.start_script_job("echo hello from $0; exit 0", title="hi", key="test")
    st = wait(s, jid)
    assert st["state"] == "succeeded"
    assert "hello from" in log(s, jid)
    assert any(j["id"] == jid and j["title"] == "hi" for j in s.list_jobs())


def test_script_job_failure_and_secrets_cleanup(tmp_path):
    s = ToolService(LocalRemote(home=str(tmp_path / "home")))
    jid = s.start_script_job('cat "$SECRETS/pw" >/dev/null && exit 3', title="x", secrets={"pw": "s3cret"})
    st = wait(s, jid)
    assert st["state"] == "failed" and st["exit_code"] == 3
    assert not (Path(s.workdir) / "jobs" / jid / "secrets").exists()


def test_batch_download_job_runs_every_step_in_order(svc, tmp_path):
    store = tmp_path / "depot"
    cmds = [build_command(get_command("binaries download"), {"id": "a1", "depot-store": str(store),
                          "depot-download-activation-code-file": "GOOD-CODE"}, secret_dir="/pending"),
            build_command(get_command("metadata download"), {"depot-store": str(store),
                          "depot-download-activation-code-file": "GOOD-CODE"}, secret_dir="/pending")]
    jid = svc.start_job(cmds, title="batch", key="batch", meta={"ids": ["a1"]})
    st = wait(svc, jid)
    out = log(svc, jid)
    assert st["state"] == "succeeded", out
    assert "Step 1 of 2" in out and "Step 2 of 2" in out
    assert out.index("binaries download") < out.index("metadata download")
    job = next(j for j in svc.list_jobs() if j["id"] == jid)
    assert job["ids"] == ["a1"]


def test_batch_stops_at_first_failure(svc, tmp_path):
    cmds = [build_command(get_command("binaries download"), {"id": "a1", "depot-store": str(tmp_path / "d"),
                          "depot-download-activation-code-file": "BAD"}, secret_dir="/pending"),
            build_command(get_command("metadata download"), {"depot-store": str(tmp_path / "d"),
                          "depot-download-activation-code-file": "GOOD-CODE"}, secret_dir="/pending")]
    jid = svc.start_job(cmds, title="batch")
    assert wait(svc, jid)["state"] == "failed"
    assert "Step 2 of 2" not in log(svc, jid)


# ------------------------------------------------------------------ export / import
def test_export_zips_the_folder_with_progress_and_manifest(svc, tmp_path):
    src = tmp_path / "html"
    make_depot(src)
    out = tmp_path / "out" / "vcf-depot.zip"
    jid = svc.start_script_job(repo.render_export_script(str(src), str(out), include_apache=False), title="export")
    st = wait(svc, jid)
    text = log(svc, jid)
    assert st["state"] == "succeeded", text
    assert "100%" in text and "EXPORT_ZIP=" + str(out) in text
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert "PROD/COMP/VCENTER/VMware-VCSA-all-9.1.2.0100-26005978.iso" in names
        assert "PROD/vsan/hcl/all.json" in names
        manifest = json.loads(z.read("_vcfw/export.json"))
        assert manifest["source"] == str(src) and manifest["files"] == 3


def test_export_refuses_when_destination_is_inside_the_source(svc, tmp_path):
    src = tmp_path / "html"
    make_depot(src)
    jid = svc.start_script_job(repo.render_export_script(str(src), str(src / "x.zip"), include_apache=False),
                               title="export")
    assert wait(svc, jid)["state"] == "failed"
    assert "inside the folder" in log(svc, jid)


def test_import_extracts_into_web_root_and_skips_wizard_files(svc, tmp_path):
    src = tmp_path / "html"
    make_depot(src)
    zp = tmp_path / "x.zip"
    wait(svc, svc.start_script_job(repo.render_export_script(str(src), str(zp), include_apache=False), title="e"))
    dest = tmp_path / "airgap" / "html"
    jid = svc.start_script_job(repo.render_extract_script(str(zp), str(dest)), title="import")
    st = wait(svc, jid)
    assert st["state"] == "succeeded", log(svc, jid)
    assert (dest / "PROD/COMP/VCENTER/VMware-VCSA-all-9.1.2.0100-26005978.iso").stat().st_size == 5000
    assert not (dest / "_vcfw").exists()
    assert "100%" in log(svc, jid)


def test_import_blocks_zip_slip(svc, tmp_path):
    zp = tmp_path / "evil.zip"
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("../../escape.txt", "x")
        z.writestr("PROD/ok.txt", "x")
    dest = tmp_path / "web"
    jid = svc.start_script_job(repo.render_extract_script(str(zp), str(dest)), title="import")
    assert wait(svc, jid)["state"] == "failed"
    assert not (tmp_path / "escape.txt").exists()
    assert "unsafe path" in log(svc, jid)


# ------------------------------------------------------------------ apache repo
def cfg(**kw):
    base = dict(server_name="depot.lab.local", ip="10.0.0.9", web_root="/var/www/html", mode="https-basic",
                username="vcfdepot")
    base.update(kw)
    return repo.RepoConfig(**base)


def test_apache_conf_protects_comp_and_metadata_only():
    conf = repo.render_apache_conf(cfg())
    assert "SSLEngine on" in conf and "SSLProtocol -all +TLSv1.2 +TLSv1.3" in conf
    assert 'DocumentRoot "/var/www/html"' in conf
    for d in ("PROD/COMP", "PROD/metadata"):
        block = conf.split(f'<Directory "/var/www/html/{d}">', 1)[1].split("</Directory>", 1)[0]
        assert "Require valid-user" in block and "AuthType Basic" in block
    hcl = conf.split('<Directory "/var/www/html/PROD/vsan/hcl">', 1)[1].split("</Directory>", 1)[0]
    assert "Require all granted" in hcl
    assert "<VirtualHost *:80>" in conf and "Redirect permanent / https://depot.lab.local/" in conf


def test_apache_conf_http_mode_has_no_tls_and_no_auth():
    conf = repo.render_apache_conf(cfg(mode="http"))
    assert "SSLEngine" not in conf and "AuthType" not in conf
    assert "<VirtualHost *:80>" in conf


def test_repo_script_installs_offline_extracts_and_configures():
    sh = repo.render_repo_script(cfg(zip_path="/data/vcf-depot.zip"), secret_dir="/run/s")
    assert "_vcfw/apache-debs/" in sh                                   # offline install from the export
    assert "apt-get install -y -q --no-download --no-install-recommends" in sh   # all-or-nothing, never dpkg -i
    assert "dpkg -i" not in sh
    assert "dpkg --print-architecture" in sh and '"all"' in sh            # native arch only (no :i386 from multiarch)
    assert "dpkg --audit" in sh                                         # refuse to run on a broken package system
    assert "apt-get install -y -q apache2" in sh                        # online fallback
    assert "a2enmod ssl" in sh and "a2dissite 000-default" in sh
    assert "apachectl configtest" in sh
    assert "/data/vcf-depot.zip" in sh
    assert sh.index("Extracting") < sh.index("a2ensite")
    assert "DEPOT_URL=https://depot.lab.local" in sh


def test_repo_script_without_zip_serves_existing_folder():
    sh = repo.render_repo_script(cfg(zip_path=None, web_root="/srv/depot"), secret_dir="/run/s")
    assert "Extracting" not in sh and '"/srv/depot"' in repo.render_apache_conf(cfg(web_root="/srv/depot"))


def test_repo_config_validation():
    with pytest.raises(repo.RepoError):
        cfg(web_root="/").validate()
    with pytest.raises(repo.RepoError):
        cfg(zip_path="relative.zip").validate()
    with pytest.raises(repo.RepoError):
        cfg(mode="ftp").validate()
    with pytest.raises(repo.RepoError):
        cfg(server_name="bad name;rm").validate()

def test_repo_script_detects_ports_held_without_a_socket():
    sh = repo.render_repo_script(cfg(port=8443), secret_dir="$SECRETS")
    assert "</dev/tcp/$a/8443" in sh and "Kubernetes ingress" in sh
    assert '"$SECRETS/basic-auth-password"' in sh            # job secrets dir expands at run time
    assert "Listen 8443" in repo.render_apache_conf(cfg(port=8443))
    assert "<VirtualHost *:80>" not in repo.render_apache_conf(cfg(port=8443))


def test_export_bundles_apache_debs_when_present(svc, tmp_path):
    """The bash step downloads .debs into $DEBS; the python zip step must receive that path."""
    sh = repo.render_export_script("/var/www/html", "/tmp/x.zip", include_apache=True)
    assert 'DEBS="$DEBS"' in sh
    src = tmp_path / "html"
    make_depot(src)
    debs = tmp_path / "debs"
    debs.mkdir()
    (debs / "apache2_2.4_amd64.deb").write_bytes(b"deb")
    out = tmp_path / "o.zip"
    script = repo.render_export_script(str(src), str(out), include_apache=False).replace(
        'DEBS=""', f'DEBS={debs}')
    st = wait(svc, svc.start_script_job(script, title="e"))
    assert st["state"] == "succeeded", log(svc, st["id"])
    with zipfile.ZipFile(out) as z:
        assert "_vcfw/apache-debs/apache2_2.4_amd64.deb" in z.namelist()
        assert json.loads(z.read("_vcfw/export.json"))["apache_debs"] == ["apache2_2.4_amd64.deb"]


def test_export_resolves_apache_like_apt_would_on_an_empty_system():
    sh = repo.render_export_script("/var/www/html", "/tmp/x.zip", include_apache=True)
    assert "--download-only" in sh and "Dir::State::status=" in sh   # full closure, alternatives resolved by apt
    assert "APT::Architectures=" in sh                                # multiarch hosts must not pull :i386
    assert "apt-cache depends" not in sh


# ---------------------------------------------------------------- download tool in the zip + standalone setup .sh
import os  # noqa: E402
import stat  # noqa: E402
import subprocess  # noqa: E402
import tarfile  # noqa: E402


def make_tool(root: Path, tarball: bool = False) -> Path:
    t = root / "VCF-Download"
    (t / "bin").mkdir(parents=True)
    (t / "bin" / "vcf-download-tool").write_text("#!/bin/sh\necho 9.1.2\n")
    (t / "bin" / "vcf-download-tool").chmod(0o755)
    (t / "lib").mkdir()
    (t / "lib" / "a.jar").write_bytes(b"x" * 100)
    (t / "log").mkdir()
    (t / "log" / "vdt.log").write_text("secret-ish log")
    if tarball:
        with tarfile.open(t / "vcf-download-tool-9.1.2.0.25936684.tar.gz", "w:gz") as tf:
            tf.add(t / "bin", arcname="bin")
            tf.add(t / "lib", arcname="lib")
    return t


def test_export_includes_the_download_tool_folder_and_the_setup_script(svc, tmp_path):
    src = tmp_path / "html"
    make_depot(src)
    tool = make_tool(tmp_path)
    out = tmp_path / "out" / "vcf-depot.zip"
    setup = repo.render_setup_sh({}, "9.9.9")
    jid = svc.start_script_job(repo.render_export_script(str(src), str(out), tool_root=str(tool), setup_script=setup),
                               title="export")
    st = wait(svc, jid)
    text = log(svc, jid)
    assert st["state"] == "succeeded", text
    sh = tmp_path / "out" / "vcf-depot-setup.sh"
    assert "SETUP_SH=" + str(sh) in text and "Including the VCF Download Tool" in text
    assert sh.read_text() == setup.rstrip("\n") + "\n" and os.stat(sh).st_mode & stat.S_IXUSR
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert "_vcfw/vcf-download-tool/VCF-Download/bin/vcf-download-tool" in names
        assert "_vcfw/vcf-download-tool/VCF-Download/lib/a.jar" in names
        assert not any("/log/" in n for n in names)
        assert z.read("_vcfw/setup-offline-depot.sh").decode() == sh.read_text()
        m = json.loads(z.read("_vcfw/export.json"))
        assert m["download_tool"] == "VCF-Download" and m["setup_script"] == "_vcfw/setup-offline-depot.sh"
    # the tool never lands in the web root
    dest = tmp_path / "airgap" / "html"
    wait(svc, svc.start_script_job(repo.render_extract_script(str(out), str(dest)), title="import"))
    assert not (dest / "_vcfw").exists() and (dest / "PROD").is_dir()


def test_export_prefers_the_original_tool_tarball(svc, tmp_path):
    src = tmp_path / "html"
    make_depot(src)
    tool = make_tool(tmp_path, tarball=True)
    out = tmp_path / "x.zip"
    st = wait(svc, svc.start_script_job(repo.render_export_script(str(src), str(out), tool_root=str(tool)), title="e"))
    assert st["state"] == "succeeded"
    with zipfile.ZipFile(out) as z:
        tool_names = [n for n in z.namelist() if n.startswith("_vcfw/vcf-download-tool/")]
    assert tool_names == ["_vcfw/vcf-download-tool/vcf-download-tool-9.1.2.0.25936684.tar.gz"]
    assert not (tmp_path / "x-setup.sh").exists()


@pytest.mark.parametrize("tarball", [False, True])
def test_setup_script_unpacks_the_bundled_tool(svc, tmp_path, tarball):
    src = tmp_path / "html"
    make_depot(src)
    out = tmp_path / "x.zip"
    wait(svc, svc.start_script_job(repo.render_export_script(str(src), str(out), tool_root=str(make_tool(tmp_path, tarball))),
                                   title="e"))
    dest = tmp_path / "opt" / "vcfdt"
    r = subprocess.run(["python3", "-", str(out), str(dest)], input=repo._SETUP_PY_TOOL, text=True, capture_output=True)
    assert r.returncode == 0, r.stderr
    b = next(dest.rglob("bin/vcf-download-tool"))
    assert os.access(b, os.X_OK) and "run " + str(b) in r.stdout


def _setup_sh(tmp_path, defaults=None) -> Path:
    p = tmp_path / "kit" / "vcf-depot-setup.sh"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(repo.render_setup_sh(defaults or {}, "9.9.9"))
    return p


def test_setup_script_is_valid_bash_and_documents_its_options(tmp_path):
    p = _setup_sh(tmp_path)
    assert subprocess.run(["bash", "-n", str(p)]).returncode == 0
    r = subprocess.run(["bash", str(p), "--help"], capture_output=True, text=True)
    assert r.returncode == 0 and "--password-file" in r.stdout and "--tool-dir" in r.stdout
    assert "set -euo" not in r.stdout


def test_setup_script_dry_run_finds_the_zip_next_to_it_and_renders_the_same_setup(tmp_path):
    p = _setup_sh(tmp_path)
    zp = p.parent / "vcf-depot.zip"
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("PROD/COMP/x", "1")
    r = subprocess.run(["bash", str(p), "--dry-run", "--yes", "--server-name", "depot.lab.local", "--ip", "10.0.0.5",
                        "--web-root", "/srv/depot"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    expect = repo.render_repo_script(repo.RepoConfig(server_name="depot.lab.local", ip="10.0.0.5", web_root="/srv/depot",
                                                     zip_path=str(zp)), "/SECRETS")
    # exactly what the Wizard runs, apart from where the (temporary) secrets live
    secrets = re.search(r"(/\S+?/tmp\.\w+)/basic-auth-password", r.stdout).group(1)
    assert r.stdout.replace(secrets, "/SECRETS") == expect
    assert f"ZIP={zp}" in r.stdout and "WEB=/srv/depot" in r.stdout and "htpasswd -iBc" in r.stdout


def test_setup_script_rejects_bad_input_without_changing_anything(tmp_path):
    p = _setup_sh(tmp_path, {"folder_only": True, "web_root": "/srv/depot"})
    r = subprocess.run(["bash", str(p), "--dry-run", "--yes", "--server-name", "bad name!", "--ip", "10.0.0.5"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert r.returncode != 0 and "server name must be" in r.stderr
    r = subprocess.run(["bash", str(p), "--dry-run", "--yes", "--server-name", "d.lab", "--ip", "10.0.0.5", "--zip",
                        str(tmp_path / "missing.zip")], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert r.returncode == 2 and "not found" in r.stdout


def test_setup_script_defaults_come_from_the_form(tmp_path):
    s = repo.render_setup_sh({"server_name": "depot.corp", "ip": "10.1.1.1", "web_root": "/srv/d", "mode": "https",
                              "port": 8443, "folder_only": True}, "9.9.9")
    for line in ("SERVER_NAME=depot.corp", "IP=10.1.1.1", "WEB_ROOT=/srv/d", "MODE=https", "PORT=8443", "FOLDER_ONLY=1"):
        assert "\n" + line + "\n" in s
