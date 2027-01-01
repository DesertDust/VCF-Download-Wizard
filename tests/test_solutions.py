"""Components -> licensable solutions (VCF/VVF platform, VKS, VKR, PAIS, DSM, AVI...)."""
import re
from pathlib import Path

from app.licensing import parse_tables
from app.vcfdt.solutions import SOLUTIONS, catalog, solution_of

REAL = (Path(__file__).parent / "fixtures" / "download_batch_912_licensing.txt").read_text()


def test_every_component_of_a_real_912_run_has_a_solution():
    todo, _ = parse_tables(REAL)
    comps = {t["component"] for t in todo}
    assert len(comps) > 45
    assert {c for c in comps if solution_of(c) == "other"} == set()


def test_well_known_components():
    expect = {"VCENTER": "core", "ESX_HOST": "core", "NSX_T_MANAGER": "core", "VROPS": "core",
              "VRLI": "ops", "HCX": "ops", "VRA": "automation", "VCF_SERVICE_HARBOR": "automation",
              "SUPERVISOR": "vks", "SUPERVISOR_SERVICE_CONTOUR": "vks", "VKS_STANDARD_PACKAGES": "vks",
              "VKR": "vkr", "SUPERVISOR_SERVICE_PAIS": "pais", "DSM": "dsm", "VCF_SERVICE_DATA_SERVICES": "dsm",
              "NSX_ALB": "avi", "VCF_SERVICE_PROTECTION_AND_RECOVERY": "recovery", "SOMETHING_NEW": "other"}
    assert {c: solution_of(c) for c in expect} == expect
    assert solution_of(" vkr ") == "vkr"


def test_catalog_is_consistent():
    keys = [s["key"] for s in SOLUTIONS]
    assert len(keys) == len(set(keys)) and keys[-1] == "other"
    seen = {}
    for s in SOLUTIONS:
        for c in s["components"]:
            assert c not in seen, f"{c} in {seen.get(c)} and {s['key']}"
            seen[c] = s["key"]
            assert re.fullmatch(r"[A-Z0-9_]+", c)
    assert all(set(s["kinds"]) <= {"install", "upgrade", "artifacts"} for s in catalog())
