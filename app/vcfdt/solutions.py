"""How downloads are categorized: by LICENCE (what Broadcom entitles) and by SOLUTION (what it is for).

Source of truth: the VCF 9.1.2 Bill of Materials (techdocs "Bill of Materials 9.1.2") - it marks every component as
part of VMware Cloud Foundation only, also part of vSphere Foundation, or an add-on (Data Services, Protection and
Recovery) - plus Broadcom's licensing FAQ (Avi Load Balancer, Live Recovery and DSM are sold separately; VKS, HCX,
VCF Automation, Operations for networks and Private AI Services are part of VCF). Component names are the ones
vcf-download-tool 9.1.x prints (`releases list` shows all 65 of them).

  licence  "vvf"  in vSphere Foundation and VCF       "vcf"  VCF only
           "dsm" / "recovery" / "avi"                  separately licensed add-ons
Anything unknown goes to solution "other" with licence "vcf", so nothing disappears silently.
"""
from __future__ import annotations

LICENCES: list[dict] = [
    {"key": "vcf", "title": "VMware Cloud Foundation (VCF)", "short": "VCF", "base": True, "covers": ["vcf", "vvf"],
     "text": "vSphere, vSAN, NSX, VCF Operations, VCF Automation, HCX, VKS and Private AI Services"},
    {"key": "vvf", "title": "vSphere Foundation (VVF)", "short": "VVF", "base": True, "covers": ["vvf"],
     "text": "vSphere, vSAN, VCF Operations (incl. logs) and VKS — no NSX, Automation, HCX or Private AI"},
    {"key": "avi", "title": "Avi Load Balancer", "short": "AVI", "base": False, "covers": ["avi"],
     "text": "Add-on, licensed separately"},
    {"key": "dsm", "title": "Data Services Manager", "short": "DSM", "base": False, "covers": ["dsm"],
     "text": "Add-on (TrueSource data services), licensed separately"},
    {"key": "recovery", "title": "Live Recovery (Protection and Recovery)", "short": "Live Recovery", "base": False,
     "covers": ["recovery"], "text": "Add-on, licensed separately"},
]

SOLUTIONS: list[dict] = [
    {"key": "platform", "title": "vSphere, vSAN & NSX", "short": "Platform",
     "text": "VCF Installer / SDDC Manager, ESX, vCenter, NSX, vSAN witness & file services, VMware Tools"},
    {"key": "operations", "title": "VCF Operations & fleet management", "short": "Operations",
     "text": "VCF Operations, logs, license server, fleet & SDDC lifecycle, depot, identity broker, services runtime"},
    {"key": "networks", "title": "Operations for networks & HCX", "short": "Networks & HCX",
     "text": "Network visibility and HCX workload migration"},
    {"key": "automation", "title": "VCF Automation & VCF services", "short": "Automation",
     "text": "VCF Automation and the VCF services it runs (Harbor, Argo CD, secret store, object store…)"},
    {"key": "kubernetes", "title": "Supervisor & VKS", "short": "VKS",
     "text": "Supervisor, vSphere Kubernetes Service, Supervisor services, VKS add-ons, VCF Consumption CLI"},
    {"key": "vkr", "title": "Kubernetes releases (VKR)", "short": "VKR",
     "text": "Node images for VKS clusters — about 11–14 GB each"},
    {"key": "private_ai", "title": "Private AI", "short": "Private AI",
     "text": "Private AI Services and the Deep Learning VM"},
    {"key": "avi", "title": "Avi Load Balancer", "short": "AVI", "text": "Add-on"},
    {"key": "dsm", "title": "Data Services Manager", "short": "DSM", "text": "Add-on"},
    {"key": "recovery", "title": "Live Recovery", "short": "Live Recovery",
     "text": "Add-on: Protection and Recovery appliance, proxy and VCF service"},
    {"key": "other", "title": "Other", "short": "Other", "text": "Components this Wizard version does not know yet"},
]

# component -> (solution, licence). Licence column = the BOM's "vSphere Foundation component" / "Included in VCF SKU".
COMPONENTS: dict[str, tuple[str, str]] = {
    # platform
    "SDDC_MANAGER_VCF": ("platform", "vvf"),      # VVF: "Yes (VCF Installer only)"
    "ESX_HOST": ("platform", "vvf"), "ESX_HOST_ARM64": ("platform", "vvf"), "VCENTER": ("platform", "vvf"),
    "VSAN_ESA_WITNESS": ("platform", "vvf"), "VSAN_OSA_WITNESS": ("platform", "vvf"),
    "VSAN_FILE_SERVICES": ("platform", "vvf"), "VMTOOLS": ("platform", "vvf"), "VMRC": ("platform", "vvf"),
    "GOSC": ("platform", "vvf"), "VCFDT": ("platform", "vvf"),
    "NSX_T_MANAGER": ("platform", "vcf"),
    # operations & fleet
    "VROPS": ("operations", "vvf"), "VCF_OPS_CLOUD_PROXY": ("operations", "vvf"),
    "VCF_LICENSE_SERVER": ("operations", "vvf"), "VRO": ("operations", "vvf"), "VCF_FLEET_LCM": ("operations", "vvf"),
    "VCF_SDDC_LCM": ("operations", "vvf"), "DEPOT_SERVICE": ("operations", "vvf"),
    "TELEMETRY_ACCEPTOR": ("operations", "vvf"), "VSP": ("operations", "vvf"), "VRLI": ("operations", "vvf"),
    "VIDB": ("operations", "vcf"), "VCF_OBSERVABILITY_DATA_PLATFORM": ("operations", "vcf"),
    "VCFMS_METRICS_STORE": ("operations", "vcf"), "VCF_SALT": ("operations", "vcf"),
    "VCF_SALT_RAAS": ("operations", "vcf"),
    # networks & HCX
    "VRNI": ("networks", "vcf"), "HCX": ("networks", "vcf"),
    # automation + VCF services ("Included in VCF SKU: Yes")
    "VRA": ("automation", "vcf"), "VKSM_EXTENSIONS": ("automation", "vcf"),
    "VCF_SERVICE_MIGRATION": ("automation", "vcf"), "VCF_SERVICE_VCD_MIGRATION_BACKEND": ("automation", "vcf"),
    "VCF_SERVICE_ARGOCD": ("automation", "vcf"), "VCF_SERVICE_CONFIGURATION": ("automation", "vcf"),
    "VCF_SERVICE_ENCRYPTION_MANAGEMENT": ("automation", "vcf"), "VCF_SERVICE_METRICS_AGGREGATOR": ("automation", "vcf"),
    "VCF_SERVICE_HARBOR": ("automation", "vcf"), "VCF_SERVICE_SECRET_STORE": ("automation", "vcf"),
    "VCF_SERVICE_NATIVE_OBJECT_STORE": ("automation", "vcf"), "VCF_SERVICE_VSAN_BACKEND": ("automation", "vcf"),
    # kubernetes (Supervisor services table)
    "SUPERVISOR": ("kubernetes", "vvf"), "VKS_STANDARD_PACKAGES": ("kubernetes", "vvf"),
    "SUPERVISOR_SERVICE_VKS": ("kubernetes", "vvf"), "SUPERVISOR_SERVICE_HARBOR": ("kubernetes", "vvf"),
    "SUPERVISOR_SERVICE_CA_CLUSTERISSUER": ("kubernetes", "vvf"), "SUPERVISOR_SERVICE_CONTOUR": ("kubernetes", "vvf"),
    "SUPERVISOR_SERVICE_EXTDNS": ("kubernetes", "vvf"),
    "SUPERVISOR_SERVICE_SUPERVISOR_MANAGEMENT_PROXY": ("kubernetes", "vvf"),
    "SUPERVISOR_SERVICE_LCI": ("kubernetes", "vvf"), "SUPERVISOR_SERVICE_NATIVE_OBJECT_STORE": ("kubernetes", "vvf"),
    "SUPERVISOR_SERVICE_METRICS_AGGREGATOR": ("kubernetes", "vvf"),
    "SUPERVISOR_SERVICE_ARGOCD": ("kubernetes", "vcf"), "VCF_SERVICE_VKSM_AUTO_ATTACH": ("kubernetes", "vcf"),
    "VCF_CONSUMPTION_CLI": ("kubernetes", "vvf"), "VCF_CONSUMPTION_CLI_PLUGINS": ("kubernetes", "vvf"),
    "VKR": ("vkr", "vvf"),
    # private AI (VCF only)
    "SUPERVISOR_SERVICE_PAIS": ("private_ai", "vcf"), "DLVM": ("private_ai", "vcf"),
    # add-ons
    "NSX_ALB": ("avi", "avi"),
    "DSM": ("dsm", "dsm"), "VCF_SERVICE_DATA_SERVICES": ("dsm", "dsm"),
    "VLR": ("recovery", "recovery"), "VLR_EDGE": ("recovery", "recovery"),
    "VCF_SERVICE_PROTECTION_AND_RECOVERY": ("recovery", "recovery"),
}
# new components of a known family (checked after exact names, longest first)
PREFIXES: list[tuple[str, tuple[str, str]]] = [
    ("SUPERVISOR_SERVICE_", ("kubernetes", "vvf")), ("VCF_SERVICE_", ("automation", "vcf")),
    ("NSX_ALB", ("avi", "avi")), ("VLR", ("recovery", "recovery")), ("ESX_HOST", ("platform", "vvf")),
    ("VSAN_", ("platform", "vvf")),
]


def classify(component: str) -> tuple[str, str]:
    """(solution, licence) for a vcf-download-tool component name."""
    c = (component or "").strip().upper()
    if c in COMPONENTS:
        return COMPONENTS[c]
    for p, v in sorted(PREFIXES, key=lambda x: -len(x[0])):
        if c.startswith(p):
            return v
    return ("other", "vcf")


def solution_of(component: str) -> str:
    return classify(component)[0]


def licence_of(component: str) -> str:
    return classify(component)[1]


def catalog() -> dict:
    return {"licences": LICENCES, "solutions": SOLUTIONS,
            "components": {k: {"solution": s, "licence": li} for k, (s, li) in COMPONENTS.items()},
            "prefixes": [{"prefix": p, "solution": s, "licence": li} for p, (s, li) in PREFIXES]}
