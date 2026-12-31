"""Depot inventory (packages per component/version) and cleanup planning."""
import subprocess
import time

import pytest

from app import depot_inventory as inv

NOW = 1_800_000_000.0
DAY = 86400


def scan(*files, sections=""):
    """files: (size, age_days, relpath under PROD/COMP)"""
    lines = ["TOTAL=123456"]
    lines += [s for s in sections.splitlines() if s]
    lines += [f"F\t{size}\t{NOW - age * DAY:.1f}\t{rel}" for size, age, rel in files]
    return "\n".join(lines)


SAMPLE = scan(
    (9_700_000_000, 10, "VCENTER/VMware-VCSA-all-9.1.2.0100-26005978.iso"),
    (9_600_000_000, 60, "VCENTER/VMware-VCSA-all-9.1.2.0.25900001.iso"),
    (9_500_000_000, 120, "VCENTER/VMware-VCSA-all-9.1.1.0.25700001.iso"),
    (2_000_000_000, 200, "VCENTER/VMware-vCenter-Server-Appliance-9.0.1.0.24957454-updaterepo.zip"),
    (8_400_000_000, 30, "NSX_T_MANAGER/nsx-unified-appliance-9.1.2.0.25929667.ova"),
    (100, 30, "NSX_T_MANAGER/nsx-unified-appliance-9.1.2.0.25929667.ova.sha256"),
    (8_300_000_000, 150, "NSX_T_MANAGER/nsx-unified-appliance-9.1.1.0.25600000.ova"),
    (5_000, 150, "SDDC_MANAGER_VCF/lcm/manifest/manifest.json"),
    (1_000_000, 90, "SDDC_MANAGER_VCF/bundle-124941.tar"),
    (0, 90, "VSP/vsp-9.1.2.0.25927683.ova"),
    (500_000_000, 1, "HCX/VMware-HCX-9.1.2.0.25930811.ova.part"),
    sections="SEC=2048 PROD/metadata\nSEC=900 PROD/vsan/hcl",
)


def comp(rep, name):
    return next(c for c in rep["components"] if c["name"] == name)


def test_groups_files_into_packages_by_build():
    rep = inv.parse_scan(SAMPLE)
    vc = comp(rep, "VCENTER")
    assert [p["build"] for p in vc["packages"]] == ["26005978", "25900001", "25700001", "24957454"]   # newest first
    assert vc["packages"][0]["version"] == "9.1.2.0100"
    nsx = comp(rep, "NSX_T_MANAGER")
    assert len(nsx["packages"][0]["files"]) == 2 and nsx["packages"][0]["bytes"] == 8_400_000_100
    assert rep["sections"] == [{"path": "PROD/metadata", "kb": 2048}, {"path": "PROD/vsan/hcl", "kb": 900}]


def test_unversioned_files_are_support_files_never_packages():
    sddc = comp(inv.parse_scan(SAMPLE), "SDDC_MANAGER_VCF")
    assert sddc["packages"] == []
    assert {f["path"] for f in sddc["other_files"]} == {"SDDC_MANAGER_VCF/lcm/manifest/manifest.json",
                                                         "SDDC_MANAGER_VCF/bundle-124941.tar"}


def test_incomplete_downloads_are_detected():
    rep = inv.parse_scan(SAMPLE)
    assert comp(rep, "HCX")["packages"][0]["incomplete"] is True        # .part
    assert comp(rep, "VSP")["packages"][0]["incomplete"] is True        # zero bytes


def test_plan_keeps_newest_n_and_marks_older_for_removal():
    rep = inv.plan(inv.parse_scan(SAMPLE), {"keep_versions": 2, "min_age_days": 14, "remove_incomplete": True}, now=NOW)
    vc = {p["build"]: p for p in comp(rep, "VCENTER")["packages"]}
    assert vc["26005978"]["action"] == "keep" and "newest" in vc["26005978"]["reason"]
    assert vc["25900001"]["action"] == "keep"
    assert vc["25700001"]["action"] == "remove" and "older" in vc["25700001"]["reason"]
    assert vc["24957454"]["action"] == "remove"
    assert rep["summary"]["remove_bytes"] == 9_500_000_000 + 2_000_000_000 + 0 + 500_000_000
    assert rep["summary"]["remove_packages"] == 4


def test_plan_recent_downloads_and_pins_and_releases_are_protected():
    rules = {"keep_versions": 1, "min_age_days": 14, "remove_incomplete": False,
             "pinned": ["VCENTER|24957454"], "protect_releases": ["9.1.1"]}
    boms = {"9.1.1": ["VCENTER|25700001"]}
    rep = inv.plan(inv.parse_scan(SAMPLE), rules, boms=boms, now=NOW)
    vc = {p["build"]: p for p in comp(rep, "VCENTER")["packages"]}
    assert vc["26005978"]["action"] == "keep"
    assert vc["25900001"]["action"] == "remove"
    assert vc["25700001"]["action"] == "keep" and "VCF 9.1.1" in vc["25700001"]["reason"]
    assert vc["24957454"]["action"] == "keep" and "pinned" in vc["24957454"]["reason"].lower()
    hcx = comp(rep, "HCX")["packages"][0]
    assert hcx["action"] == "keep"                                        # incomplete, but removal switched off


def test_recent_package_is_kept_even_if_old_version():
    s = scan((1, 2, "VRLI/vrli-9.0.0.0.24000000.ova"), (1, 30, "VRLI/vrli-9.1.0.0.25000000.ova"),
             (1, 30, "VRLI/vrli-9.1.1.0.25500000.ova"))
    rep = inv.plan(inv.parse_scan(s), {"keep_versions": 1, "min_age_days": 14}, now=NOW)
    p = {x["build"]: x for x in comp(rep, "VRLI")["packages"]}
    assert p["24000000"]["action"] == "keep" and "days ago" in p["24000000"]["reason"]
    assert p["25000000"]["action"] == "remove"


def test_never_clean_components():
    rep = inv.plan(inv.parse_scan(SAMPLE), {"keep_versions": 1, "min_age_days": 0, "never_clean": ["VCENTER"]}, now=NOW)
    assert all(p["action"] == "keep" for p in comp(rep, "VCENTER")["packages"])


def test_bundle_ids_attach_from_index():
    rep = inv.plan(inv.parse_scan(SAMPLE), {"keep_versions": 1}, ids={"VCENTER|25700001": "abc-123"}, now=NOW)
    vc = {p["build"]: p for p in comp(rep, "VCENTER")["packages"]}
    assert vc["25700001"]["bundle_id"] == "abc-123" and vc["26005978"]["bundle_id"] is None


def test_index_from_list_table_uses_component_and_build():
    table = {"columns": ["ID", "Component", "Version"], "rows": [
        {"ID": "b8609b46-54c8-5b75-8fa5-7fec200f49fd", "Component": "VCENTER", "Version": "9.1.2.0100.26005978"},
        {"ID": "x", "Component": "NSX_T_MANAGER", "Version": "bogus"}]}
    assert inv.index_from_table(table) == {"VCENTER|26005978": "b8609b46-54c8-5b75-8fa5-7fec200f49fd"}


def test_cleanup_script_uses_tool_for_known_ids_and_rm_for_the_rest(tmp_path):
    store = tmp_path / "depot"
    for rel in ["VCENTER/VMware-VCSA-all-9.1.1.0.25700001.iso", "VCENTER/VMware-VCSA-all-9.1.2.0.25900001.iso",
                "NSX_T_MANAGER/nsx-unified-appliance-9.1.1.0.25600000.ova", "NSX_T_MANAGER/keep.ova"]:
        f = store / "PROD" / "COMP" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x" * 10)
    tool = tmp_path / "vdt"
    tool.write_text("#!/bin/bash\necho \"TOOL $*\" >> " + str(tmp_path / "calls") + "\n")
    tool.chmod(0o755)
    pkgs = [{"component": "VCENTER", "build": "25700001", "bundle_id": "abc-123",
             "files": [{"path": "VCENTER/VMware-VCSA-all-9.1.1.0.25700001.iso"}]},
            {"component": "NSX_T_MANAGER", "build": "25600000", "bundle_id": None,
             "files": [{"path": "NSX_T_MANAGER/nsx-unified-appliance-9.1.1.0.25600000.ova"}]}]
    sh = inv.render_cleanup_script(str(store), pkgs, tool_bin=str(tool))
    r = subprocess.run(["bash", "-c", sh], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "binaries cleanup" in (tmp_path / "calls").read_text() and "--id=abc-123" in (tmp_path / "calls").read_text()
    left = sorted(p.name for p in (store / "PROD" / "COMP").rglob("*") if p.is_file())
    assert left == ["VMware-VCSA-all-9.1.2.0.25900001.iso", "keep.ova"]   # tool didn't delete -> rm fallback did
    assert "Freed" in r.stdout


def test_cleanup_script_refuses_paths_outside_comp():
    bad = [{"component": "VCENTER", "build": "1", "bundle_id": None, "files": [{"path": "../../etc/passwd"}]}]
    with pytest.raises(inv.InventoryError):
        inv.render_cleanup_script("/var/www/html", bad)
    bad2 = [{"component": "VCENTER", "build": "1", "bundle_id": "x;reboot", "files": [{"path": "VCENTER/a.iso"}]}]
    with pytest.raises(inv.InventoryError):
        inv.render_cleanup_script("/var/www/html", bad2, tool_bin="/opt/t")


def test_scan_script_is_valid_and_reads_a_real_tree(tmp_path):
    f = tmp_path / "PROD" / "COMP" / "VCENTER" / "VMware-VCSA-all-9.1.2.0.25900001.iso"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"x" * 5)
    (tmp_path / "PROD" / "metadata").mkdir()
    out = subprocess.run(["bash", "-c", inv.scan_script(str(tmp_path))], capture_output=True, text=True).stdout
    rep = inv.parse_scan(out)
    assert rep["exists"] and comp(rep, "VCENTER")["packages"][0]["bytes"] == 5
    assert abs(comp(rep, "VCENTER")["packages"][0]["mtime"] - time.time()) < 60
    assert subprocess.run(["bash", "-c", inv.scan_script(str(tmp_path / "nope"))],
                          capture_output=True, text=True).stdout.strip() == "MISSING"
