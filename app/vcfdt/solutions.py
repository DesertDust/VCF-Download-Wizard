"""Solutions = what Broadcom licenses separately. Maps vcf-download-tool component names to them, so the user picks
"VCF + VKS + AVI" instead of ticking 80 rows, and unlicensed add-ons (DSM, PAIS...) can be left out up front.

Component names: `binaries list` / `artifacts list` output of vcf-download-tool 9.1.x (Component column) and the
artifacts --component reference. Anything not listed here lands in "other" so nothing disappears silently.
"""
from __future__ import annotations

# order = display order. kinds: which download list(s) contain it (install/upgrade binaries, artifacts)
SOLUTIONS: list[dict] = [
    {"key": "core", "title": "VCF / VVF platform", "short": "Platform",
     "text": "vCenter, ESX, NSX, SDDC Manager, VCF Operations, fleet & identity services — the base licence",
     "kinds": ["install", "upgrade"],
     "components": ["VCENTER", "ESX_HOST", "ESX_HOST_ARM64", "NSX_T_MANAGER", "SDDC_MANAGER_VCF", "VCF_SDDC_LCM",
                    "VCF_FLEET_LCM", "VROPS", "VCF_OPS_CLOUD_PROXY", "VIDB", "DEPOT_SERVICE", "VCF_LICENSE_SERVER",
                    "TELEMETRY_ACCEPTOR", "VCFDT", "VSAN_OSA_WITNESS", "VSAN_ESA_WITNESS", "VSAN_FILE_SERVICES",
                    "VMTOOLS", "VCF_SALT", "VCF_SALT_RAAS", "VCFMS_METRICS_STORE", "VCF_OBSERVABILITY_DATA_PLATFORM",
                    "VSP"],
     "prefixes": []},
    {"key": "ops", "title": "Logs, Networks & HCX", "short": "Ops extras",
     "text": "VCF Operations for logs and for networks, HCX migration",
     "kinds": ["install", "upgrade"],
     "components": ["VRLI", "VRNI", "HCX"], "prefixes": []},
    {"key": "automation", "title": "VCF Automation & VCF services", "short": "Automation",
     "text": "VCF Automation, VCF services (Argo CD, Harbor, secret store, object store…) and the consumption CLI",
     "kinds": ["install", "upgrade", "artifacts"],
     "components": ["VRA", "VCF_CONSUMPTION_CLI", "VCF_CONSUMPTION_CLI_PLUGINS"],
     "prefixes": ["VCF_SERVICE_"]},
    {"key": "vks", "title": "VKS — vSphere Kubernetes Service", "short": "VKS",
     "text": "Supervisor, VKS and its Supervisor services (Contour, Harbor, Argo CD, External DNS…), VKS add-ons",
     "kinds": ["artifacts"],
     "components": ["SUPERVISOR", "VKS_STANDARD_PACKAGES", "VKSM_EXTENSIONS", "VCF_SERVICE_VKSM_AUTO_ATTACH"],
     "prefixes": ["SUPERVISOR_SERVICE_"]},
    {"key": "vkr", "title": "VKR — Kubernetes releases", "short": "VKR",
     "text": "Node images for VKS clusters. Large: about 11–14 GB per release",
     "kinds": ["artifacts"], "components": ["VKR"], "prefixes": []},
    {"key": "pais", "title": "PAIS — Private AI Services", "short": "PAIS",
     "text": "Private AI add-on (separate licence)", "kinds": ["artifacts"],
     "components": ["SUPERVISOR_SERVICE_PAIS"], "prefixes": []},
    {"key": "dsm", "title": "DSM — Data Services Manager", "short": "DSM",
     "text": "Databases as a service add-on (separate licence)", "kinds": ["artifacts", "install", "upgrade"],
     "components": ["DSM", "VCF_SERVICE_DATA_SERVICES"], "prefixes": []},
    {"key": "avi", "title": "AVI — Avi Load Balancer", "short": "AVI",
     "text": "Load balancer add-on (separate licence). Not part of “only what the Installer needs”",
     "kinds": ["install", "upgrade"], "components": ["NSX_ALB"], "prefixes": ["NSX_ALB", "AVI"]},
    {"key": "recovery", "title": "Live Recovery", "short": "Recovery",
     "text": "Protection and recovery service (separate licence)", "kinds": ["artifacts", "install", "upgrade"],
     "components": ["VCF_SERVICE_PROTECTION_AND_RECOVERY"], "prefixes": ["VRMS", "SRM", "LIVE_RECOVERY"]},
    {"key": "other", "title": "Other", "short": "Other",
     "text": "Components this Wizard version does not know yet", "kinds": ["install", "upgrade", "artifacts"],
     "components": [], "prefixes": []},
]


def solution_of(component: str) -> str:
    """Solution key for a component name. Exact names win over prefixes (VCF_SERVICE_DATA_SERVICES is DSM, not
    Automation), longer prefixes over shorter ones."""
    c = (component or "").strip().upper()
    for s in SOLUTIONS:
        if c in s["components"]:
            return s["key"]
    best, blen = "other", 0
    for s in SOLUTIONS:
        for p in s["prefixes"]:
            if c.startswith(p) and len(p) > blen:
                best, blen = s["key"], len(p)
    return best


def catalog() -> list[dict]:
    return [{k: s[k] for k in ("key", "title", "short", "text", "kinds", "components", "prefixes")} for s in SOLUTIONS]
