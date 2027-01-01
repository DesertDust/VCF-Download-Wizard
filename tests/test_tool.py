import os
import time
from pathlib import Path

import pytest

from app.remote import LocalRemote
from app.tool import ToolError, ToolService
from app.vcfdt.builder import build_command
from app.vcfdt.catalog import get_command

FAKE_ROOT = Path(__file__).parent / "fake_vcfdt" / "vcf-download-tool-9.1.1.0200.25801073"


@pytest.fixture()
def svc(tmp_path):
    remote = LocalRemote(home=str(tmp_path / "home"))
    s = ToolService(remote)
    s.locate(str(FAKE_ROOT))
    return s


def test_locate_accepts_root_bin_or_binary(tmp_path):
    remote = LocalRemote(home=str(tmp_path))
    for p in (FAKE_ROOT, FAKE_ROOT / "bin", FAKE_ROOT / "bin" / "vcf-download-tool"):
        info = ToolService(remote).locate(str(p))
        assert info.bin_dir == str(FAKE_ROOT / "bin")
        assert info.version == "9.1.1.0200.25801073"


def test_locate_rejects_missing_folder(tmp_path):
    with pytest.raises(ToolError, match="not found|No vcf-download-tool"):
        ToolService(LocalRemote(home=str(tmp_path))).locate(str(tmp_path / "nope"))


def test_locate_reports_tarballs(tmp_path):
    d = tmp_path / "dl"
    d.mkdir()
    (d / "vcf-download-tool-9.1.1.0.123.tar.gz").write_bytes(b"x")
    with pytest.raises(ToolError) as ei:
        ToolService(LocalRemote(home=str(tmp_path))).locate(str(d))
    assert ei.value.tarballs == [str(d / "vcf-download-tool-9.1.1.0.123.tar.gz")]


def _make_tool_tarball(tmp_path):
    import tarfile
    src = Path(__file__).parent / "fake_vcfdt" / "vcf-download-tool-9.1.1.0200.25801073"
    dl = tmp_path / "dl"
    dl.mkdir()
    tgz = dl / "vcf-download-tool-9.1.1.0200.25801073.tar.gz"
    with tarfile.open(tgz, "w:gz") as t:
        t.add(src, arcname=src.name)
    return dl, tgz


def test_locate_on_a_tarball_extracts_next_to_it_and_uses_it(tmp_path):
    dl, tgz = _make_tool_tarball(tmp_path)
    info = ToolService(LocalRemote(home=str(tmp_path))).locate(str(tgz))
    assert info.root == str(dl / "vcf-download-tool-9.1.1.0200.25801073")
    assert info.version == "9.1.1.0200.25801073"


def test_locate_on_a_non_tool_file_is_rejected(tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("x")
    with pytest.raises(ToolError):
        ToolService(LocalRemote(home=str(tmp_path))).locate(str(f))


def test_generate_depot_id(svc):
    res = svc.generate_depot_id()
    assert res["depot_id"] == "4f0c2a9e-7d3b-4b8f-9a61-2c5e8d1f0b77"
    assert "Software Depot ID" in res["output"]


def test_sync_run_uses_secret_file_and_deletes_it(svc):
    built = build_command(get_command("binaries list"), {
        "sku": "VCF", "depot-download-activation-code-file": "GOOD-CODE"}, secret_dir="IGNORED")
    res = svc.run(built)
    assert res["rc"] == 0, res["output"]
    assert res["table"]["rows"][0]["Component"] == "VCENTER"
    tmp_root = Path(svc.workdir) / "tmp"
    assert not any(tmp_root.rglob("*.txt")), "secret files must be removed after the run"


def test_sync_run_reports_auth_failure(svc):
    built = build_command(get_command("binaries list"), {
        "sku": "VCF", "depot-download-activation-code-file": "BAD"}, secret_dir="IGNORED")
    res = svc.run(built)
    assert res["rc"] == 4
    assert "Authentication failed" in res["output"]


def test_help_is_parsed_live(svc):
    h = svc.help(["binaries", "list"])
    names = [o["name"] for o in h["options"]]
    assert "brand-new-option" in names
    root = svc.help([])
    assert "binaries" in root["commands"]


def _flag(svc):
    p = Path(svc.info.root) / "conf" / "telemetry" / "telemetry.flag"
    return p.read_text() if p.exists() else ""


def test_fake_tool_reproduces_the_ceip_prompt_crash(fake_root, tmp_path):
    import subprocess
    r = subprocess.run([str(fake_root / "bin" / "vcf-download-tool"), "releases", "list"],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert r.returncode == 1 and "NoSuchElementException" in r.stdout


def test_runs_never_hang_on_first_run_ceip_prompt(svc):
    """User reported: 'Do you want to enable CEIP(Y/N)?' + NoSuchElementException when CEIP was never chosen."""
    built = build_command(get_command("binaries list"), {
        "sku": "VCF", "depot-download-activation-code-file": "GOOD-CODE"}, secret_dir="IGNORED")
    res = svc.run(built)
    assert res["rc"] == 0, res["output"]
    assert "CEIP(Y/N)" not in res["output"]
    assert "obtu.telemetry.config=DISABLE" in _flag(svc)   # privacy-preserving default when never chosen


def test_depot_id_generation_never_hangs_on_ceip(svc):
    assert svc.generate_depot_id()["depot_id"]


def test_background_jobs_never_hang_on_ceip(svc, tmp_path):
    built = build_command(get_command("binaries download"), {
        "sku": "VCF", "depot-store": str(tmp_path / "d"), "depot-download-activation-code-file": "GOOD-CODE"},
        secret_dir="IGNORED")
    assert wait_job(svc, svc.start_job(built, title="t"))["state"] == "succeeded"


def test_saved_ceip_choice_is_respected(svc):
    svc.ceip_choice = "ENABLE"
    assert svc.generate_depot_id()["depot_id"]
    assert "obtu.telemetry.config=ENABLE" in _flag(svc)


def test_existing_ceip_decision_is_not_overwritten(svc):
    svc.set_ceip("ENABLE")
    svc.generate_depot_id()
    assert "=ENABLE" in _flag(svc)


def wait_job(svc, jid, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        st = svc.job_status(jid)
        if st["state"] not in ("running", "starting"):
            return st
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def test_background_job_runs_logs_and_cleans_secrets(svc, tmp_path):
    store = tmp_path / "depot"
    built = build_command(get_command("binaries download"), {
        "sku": "VCF", "depot-store": str(store), "depot-download-activation-code-file": "GOOD-CODE"},
        secret_dir="IGNORED")
    jid = svc.start_job(built, title="test download")
    st = wait_job(svc, jid)
    assert st["state"] == "succeeded", st
    assert st["exit_code"] == 0
    log = svc.job_log(jid, 0)
    assert "Download completed successfully" in log["data"]
    assert log["next_offset"] == len(log["data"].encode())
    assert (store / "PROD" / "COMP" / "bundle.tar").exists()
    assert not (Path(svc.workdir) / "jobs" / jid / "secrets").exists()
    jobs = svc.list_jobs()
    assert jobs[0]["id"] == jid and jobs[0]["title"] == "test download"
    assert "GOOD-CODE" not in jobs[0]["display"]


def test_background_job_can_be_cancelled(svc, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_STEPS", "200")
    monkeypatch.setenv("FAKE_DELAY", "0.1")
    built = build_command(get_command("binaries download"), {
        "sku": "VCF", "depot-store": str(tmp_path / "d"), "depot-download-activation-code-file": "GOOD-CODE"},
        secret_dir="IGNORED")
    jid = svc.start_job(built, title="long")
    time.sleep(0.6)
    assert svc.job_status(jid)["state"] == "running"
    svc.cancel_job(jid)
    st = wait_job(svc, jid)
    assert st["state"] == "cancelled"
    assert not (Path(svc.workdir) / "jobs" / jid / "secrets").exists()


def test_job_ids_are_validated(svc):
    with pytest.raises(ToolError):
        svc.job_status("../../etc")


def test_purge_removes_secrets_of_lost_jobs_but_not_running_ones(svc):
    import subprocess
    jobs = Path(svc.workdir) / "jobs"
    lost = jobs / "20260101-000000-aaaaaaaa"
    (lost / "secrets").mkdir(parents=True)
    (lost / "secrets" / "code.txt").write_text("SECRET")
    (lost / "pid").write_text("999999\n")  # dead pid and no exit_code -> SIGKILLed job
    alive = jobs / "20260101-000000-bbbbbbbb"
    (alive / "secrets").mkdir(parents=True)
    proc = subprocess.Popen(["sleep", "30"])
    try:
        (alive / "pid").write_text(f"{proc.pid}\n")
        svc.purge_stale_secrets()
        assert not (lost / "secrets").exists()
        assert (alive / "secrets").exists()
    finally:
        proc.kill()


def test_purge_keeps_fresh_tmp_runs_of_other_sessions(svc):
    tmp = Path(svc.workdir) / "tmp"
    fresh, old = tmp / "fresh", tmp / "old"
    fresh.mkdir(parents=True)
    old.mkdir(parents=True)
    t = time.time() - 3 * 3600
    os.utime(old, (t, t))
    svc.purge_stale_secrets()
    assert fresh.exists()
    assert not old.exists()


def test_existing_depot_id_is_read_not_regenerated(svc):
    """9.1.2: 'generate' on an existing ID asks to regenerate (and would invalidate the activation code)."""
    first = svc.generate_depot_id()["depot_id"]
    again = svc.generate_depot_id()
    assert again["depot_id"] == first
    assert again["created"] is False
    assert "regeneration" not in again["output"].lower()
    assert again["registration_url"].startswith("https://vcf.broadcom.com/")


def test_old_misspelled_workdir_is_moved_and_linked(tmp_path):
    home = tmp_path / "h"
    old = home / ".vcf-wizzard" / "jobs" / "j1"
    old.mkdir(parents=True)
    (old / "job.json").write_text("{}")
    svc = ToolService(LocalRemote(home=str(home)))
    svc.migrate_workdir()
    assert (home / ".vcf-wizard" / "jobs" / "j1" / "job.json").exists()
    assert (home / ".vcf-wizzard").is_symlink()                      # absolute paths of running jobs keep working
    assert (home / ".vcf-wizzard" / "jobs" / "j1" / "job.json").exists()
    svc.migrate_workdir()                                             # idempotent
    assert (home / ".vcf-wizard" / "jobs" / "j1").is_dir()


def test_workdir_migration_never_overwrites_a_new_workdir(tmp_path):
    home = tmp_path / "h"
    (home / ".vcf-wizzard").mkdir(parents=True)
    (home / ".vcf-wizard").mkdir()
    (home / ".vcf-wizard" / "keep").write_text("x")
    ToolService(LocalRemote(home=str(home))).migrate_workdir()
    assert (home / ".vcf-wizard" / "keep").exists() and (home / ".vcf-wizzard").is_dir()


def test_batch_keeps_going_and_unlicensed_package_is_not_an_error(svc, tmp_path):
    """Broadcom refuses one package (403): the next step still runs and the job counts as done, with the package
    reported as Licensing Missing."""
    store = str(tmp_path / "depot")
    unlicensed = "dead0403-0000-4000-8000-000000000403"
    steps = [build_command(get_command("binaries download"), {"depot-store": store, "id": unlicensed,
                           "depot-download-activation-code-file": "GOOD-CODE"}, secret_dir="IGNORED"),
             build_command(get_command("metadata download"), {"depot-store": store,
                           "depot-download-activation-code-file": "GOOD-CODE"}, secret_dir="IGNORED")]
    jid = svc.start_job(steps, title="batch", key="download-batch", meta={"ids": [unlicensed], "store": store},
                        keep_going=True)
    st = wait_job(svc, jid)
    assert st["exit_code"] == 1 and st["state"] == "failed"          # raw result, before the log is looked at
    assert (Path(store) / "PROD" / "metadata" / "productVersionCatalog.json").exists()   # step 2 was not skipped
    st = svc.job_outcome(jid)
    assert st["state"] == "succeeded" and st["done_with_notes"] is True
    assert [(p["id"], p["component"]) for p in st["licensing_missing"]] == [(unlicensed, "DSM")]
    # cached: list_jobs / job_status see the same verdict without re-reading the logs
    assert (Path(svc.workdir) / "jobs" / jid / "result.json").exists()
    assert svc.job_status(jid)["state"] == "succeeded"
    assert svc.list_jobs()[0]["licensing_missing"][0]["component"] == "DSM"


def test_batch_without_keep_going_still_stops_at_first_failure(svc, tmp_path):
    store = str(tmp_path / "depot")
    steps = [build_command(get_command("binaries download"), {"depot-store": store,
                           "id": "dead0403-0000-4000-8000-000000000403",
                           "depot-download-activation-code-file": "GOOD-CODE"}, secret_dir="IGNORED"),
             build_command(get_command("metadata download"), {"depot-store": store,
                           "depot-download-activation-code-file": "GOOD-CODE"}, secret_dir="IGNORED")]
    st = wait_job(svc, svc.start_job(steps, title="batch"))
    assert st["state"] == "failed" and not (Path(store) / "PROD" / "metadata").exists()
