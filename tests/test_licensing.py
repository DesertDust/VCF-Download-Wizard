"""Licensing Missing: packages Broadcom does not entitle the activation code to are not download errors."""
from pathlib import Path

from app.licensing import analyse, console_causes, forbidden_ids, parse_tables

FIX = Path(__file__).parent / "fixtures"
CONSOLE = (FIX / "download_batch_912_licensing.txt").read_text()   # real 9.1.2 run: 4 steps, stopped after step 2
VDT = (FIX / "vdt_912_403.txt").read_text()                          # real vdt.log 403 lines (DSM, NOS, LCI)
DSM = "63b239e2-56e7-55b1-b19a-443b4cc20636"
# the same run with the 1.3.2 wrapper: steps 3 and 4 still run after step 2 failed
REST = ("===== Step 3 of 4: vcf-download-tool esx download\nESX download completed successfully.\n"
        "===== Step 4 of 4: vcf-download-tool metadata download\nSuccessfully downloaded vCenter upgrade info file.\n")


def test_tables_of_real_912_output_are_parsed():
    todo, summary = parse_tables(CONSOLE)
    assert len({t["id"] for t in todo}) == 85                # 38 bundles + 47 artifacts announced with their ID
    assert any(t["id"] == DSM and t["component"] == "DSM" and t["version"] == "9.1.2.0.25920607" for t in todo)
    assert sum(r["status"] == "SUCCESS" for r in summary) == 32 + 16
    assert sum(r["status"] == "FAILED" for r in summary) == 31


def test_registry_refusals_are_licensing_and_network_errors_are_not():
    causes = console_causes(CONSOLE)
    assert set(causes["SUPERVISOR_SERVICE_CONTOUR"]) == {"licensing"}          # MANIFEST_UNKNOWN
    assert "unknown" in causes["VKS_STANDARD_PACKAGES"]                       # "Exit code: 1. Output:" (empty)
    other = console_causes("[HARBOR]: Failed to pull image x (max 3 retries). Cause: dial tcp: i/o timeout\n")
    assert other == {"HARBOR": ["error"]}


def test_depot_403_lines_give_the_refused_ids():
    assert forbidden_ids(VDT) == {DSM, "21565168-7537-5753-b10b-218451193113", "96583dc6-d141-5b3c-8482-102c01340434"}
    assert forbidden_ids(VDT, ids={DSM}) == {DSM}
    assert forbidden_ids(VDT, since=2e9) == set()                               # lines older than the job: ignored


def test_every_failed_package_of_the_real_run_is_licensing_missing():
    r = analyse(CONSOLE, VDT, exit_code=1, total_steps=4, started="2026-12-31T21:21:52Z")
    comps = {(p["component"], p["version"]) for p in r["licensing_missing"]}
    assert len(r["licensing_missing"]) == 31 and r["failed_packages"] == []
    assert ("DSM", "9.1.2.0.25920607") in comps and ("SUPERVISOR_SERVICE_CONTOUR", "1.33.7") in comps
    assert next(p for p in r["licensing_missing"] if p["component"] == "DSM")["id"] == DSM
    # but ESX patches + metadata (steps 3, 4) never ran under the old stop-at-first-failure chain: still a failure
    assert r["failed_steps"] == [3, 4] and r["licensing_only"] is False


def test_job_that_failed_only_for_licensing_counts_as_done():
    r = analyse(CONSOLE + REST, VDT, exit_code=1, total_steps=4, step_rc={1: 0, 2: 1, 3: 0, 4: 0},
                started="2026-12-31T21:21:52Z")
    assert r["licensing_only"] is True and r["failed_steps"] == []


def test_a_real_error_next_to_licensing_keeps_the_job_failed():
    broken = CONSOLE.replace("MANIFEST_UNKNOWN:\n        The named manifest is not known to the registry.; "
                             "map[manifest:supervisor-service-contour/ga/1.33.7/contour]", "dial tcp: i/o timeout", 1)
    r = analyse(broken + REST, VDT, exit_code=1, total_steps=4, step_rc={1: 0, 2: 1, 3: 0, 4: 0})
    assert [p["component"] for p in r["failed_packages"]] == ["SUPERVISOR_SERVICE_CONTOUR"]
    assert r["licensing_only"] is False and r["failed_steps"] == [2]


def test_successful_job_has_nothing_to_report():
    r = analyse("Download completed successfully.\n", "", exit_code=0)
    assert r["licensing_missing"] == r["failed_packages"] == r["failed_steps"] == [] and r["licensing_only"] is False


def test_packages_that_did_download_in_a_failed_job_are_known():
    r = analyse(CONSOLE, VDT, exit_code=1, total_steps=4)
    todo, _ = parse_tables(CONSOLE)
    comp = {t["id"]: t["component"] for t in todo}
    got = [comp[i] for i in r["downloaded_ids"]]
    assert DSM not in r["downloaded_ids"]
    _, summary = parse_tables(CONSOLE)
    assert len(got) == sum(s["status"] in ("SUCCESS", "ALREADY_DOWNLOADED") for s in summary) == 54
    assert got.count("VKR") == 11                             # every VKR of that run: SUCCESS
