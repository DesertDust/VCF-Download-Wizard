"""Downloads are categorized by licence (Broadcom 9.1.2 Bill of Materials) and by solution."""
import re
from pathlib import Path

from app.licensing import parse_tables
from app.vcfdt.solutions import COMPONENTS, LICENCES, SOLUTIONS, catalog, classify, licence_of, solution_of

REAL = (Path(__file__).parent / "fixtures" / "download_batch_912_licensing.txt").read_text()
# all 65 components `releases list --vcf-version 9.1.1.0` prints (vcf-download-tool 9.1.1)
RELEASES_911 = """SDDC_MANAGER_VCF ESX_HOST NSX_T_MANAGER VCENTER HCX VCF_FLEET_LCM VCF_SDDC_LCM DEPOT_SERVICE VSP
VCFMS_METRICS_STORE VRLI VCF_OBSERVABILITY_DATA_PLATFORM VCF_SALT VCF_SALT_RAAS VROPS VCF_OPS_CLOUD_PROXY
VCF_LICENSE_SERVER VRA VIDB VRNI TELEMETRY_ACCEPTOR VCF_SERVICE_VCD_MIGRATION_BACKEND VCF_SERVICE_VSAN_BACKEND VCFDT
ESX_HOST_ARM64 VSAN_OSA_WITNESS VSAN_ESA_WITNESS VMTOOLS VSAN_FILE_SERVICES VLR VLR_EDGE DLVM VCF_CONSUMPTION_CLI VMRC
VRO SUPERVISOR_SERVICE_ARGOCD SUPERVISOR_SERVICE_NATIVE_OBJECT_STORE SUPERVISOR_SERVICE_CONTOUR SUPERVISOR_SERVICE_PAIS
SUPERVISOR_SERVICE_VKS SUPERVISOR SUPERVISOR_SERVICE_LCI SUPERVISOR_SERVICE_HARBOR
SUPERVISOR_SERVICE_SUPERVISOR_MANAGEMENT_PROXY SUPERVISOR_SERVICE_METRICS_AGGREGATOR SUPERVISOR_SERVICE_CA_CLUSTERISSUER
VKR DSM GOSC NSX_ALB SUPERVISOR_SERVICE_EXTDNS VKS_STANDARD_PACKAGES VCF_SERVICE_ARGOCD VCF_CONSUMPTION_CLI_PLUGINS
VKSM_EXTENSIONS VCF_SERVICE_HARBOR VCF_SERVICE_SECRET_STORE VCF_SERVICE_METRICS_AGGREGATOR VCF_SERVICE_DATA_SERVICES
VCF_SERVICE_PROTECTION_AND_RECOVERY VCF_SERVICE_VKSM_AUTO_ATTACH VCF_SERVICE_CONFIGURATION VCF_SERVICE_MIGRATION
VCF_SERVICE_ENCRYPTION_MANAGEMENT VCF_SERVICE_NATIVE_OBJECT_STORE""".split()


def test_every_known_component_is_mapped_explicitly():
    assert len(RELEASES_911) == 65
    assert set(RELEASES_911) <= set(COMPONENTS)
    todo, _ = parse_tables(REAL)
    assert {t["component"] for t in todo} <= set(COMPONENTS)


def test_licences_follow_the_912_bill_of_materials():
    expect = {
        # "vSphere Foundation component: Yes"
        "VCENTER": "vvf", "ESX_HOST": "vvf", "VROPS": "vvf", "VRLI": "vvf", "SUPERVISOR": "vvf", "VKR": "vvf",
        "SUPERVISOR_SERVICE_VKS": "vvf", "SUPERVISOR_SERVICE_CONTOUR": "vvf", "SDDC_MANAGER_VCF": "vvf",
        # VCF only
        "NSX_T_MANAGER": "vcf", "VRA": "vcf", "HCX": "vcf", "VRNI": "vcf", "VIDB": "vcf",
        "SUPERVISOR_SERVICE_ARGOCD": "vcf", "SUPERVISOR_SERVICE_PAIS": "vcf", "DLVM": "vcf",
        "VCF_SERVICE_HARBOR": "vcf",
        # "Included in VCF SKU: Add-on" + separately licensed
        "DSM": "dsm", "VCF_SERVICE_DATA_SERVICES": "dsm", "VCF_SERVICE_PROTECTION_AND_RECOVERY": "recovery",
        "VLR": "recovery", "NSX_ALB": "avi",
    }
    assert {c: licence_of(c) for c in expect} == expect


def test_solutions():
    assert solution_of("VKR") == "vkr" and solution_of("SUPERVISOR_SERVICE_PAIS") == "private_ai"
    assert solution_of("VCF_SERVICE_DATA_SERVICES") == "dsm"           # exact name beats the VCF_SERVICE_ prefix
    assert classify("SUPERVISOR_SERVICE_NEW_THING") == ("kubernetes", "vvf")
    assert classify("VCF_SERVICE_NEW_THING") == ("automation", "vcf")
    assert classify("TOTALLY_NEW") == ("other", "vcf")
    assert solution_of(" vkr ") == "vkr"


def test_catalog_is_consistent():
    sol = {s["key"] for s in SOLUTIONS}
    lic = {li["key"] for li in LICENCES}
    assert [s["key"] for s in SOLUTIONS][-1] == "other"
    for c, (s, li) in COMPONENTS.items():
        assert re.fullmatch(r"[A-Z0-9_]+", c) and s in sol and li in lic
    vcf = next(li for li in LICENCES if li["key"] == "vcf")
    assert set(vcf["covers"]) == {"vcf", "vvf"}                       # VCF includes everything VVF has
    cat = catalog()
    assert cat["components"]["NSX_ALB"] == {"solution": "avi", "licence": "avi"}
