# How the Wizard categorizes downloads

Two independent questions decide what gets listed and downloaded:

1. **Licence — what may I download?** Chosen once: the base licence (VCF or VVF) plus the add-ons you own
   (Avi Load Balancer, Data Services Manager, Live Recovery). Packages outside it are hidden.
2. **Solution — what do I actually need?** Within the licence, tick the parts you run
   (Platform, Operations, Networks & HCX, Automation, Supervisor & VKS, Kubernetes releases, Private AI, add-ons).

The third axis — *install / upgrade / workload artifacts / ESX / metadata* ("1. Tick what you need") — says which
vcf-download-tool list a package comes from. It is not a licence question, so it stays separate.

## Source of truth

The mapping component → (solution, licence) lives in `app/vcfdt/solutions.py` and follows Broadcom's
**VCF 9.1.2 Bill of Materials** (techdocs → VCF 9.1 → Release Notes → Bill of Materials 9.1.2):

| BOM column | Licence class | Covered by |
|---|---|---|
| "vSphere Foundation component: Yes" | `vvf` | VVF and VCF |
| "vSphere Foundation component: -" | `vcf` | VCF only |
| VCF services "Included in VCF SKU: Add-on" (Data Services, Protection and Recovery) | `dsm` / `recovery` | the add-on |
| Avi Load Balancer (`NSX_ALB`) — not in the BOM, sold separately per the VCF 9.1 licensing FAQ | `avi` | the add-on |

Examples: NSX, VCF Automation, HCX, Operations for networks, Identity broker, Argo CD Supervisor service and Private AI
Services are VCF only. vCenter, ESX, VCF Operations, log management, Supervisor, VKS, its Supervisor services and the
Kubernetes releases are also part of VVF. All 65 components `releases list` prints for 9.1.1 are mapped explicitly;
new ones of a known family (`SUPERVISOR_SERVICE_*`, `VCF_SERVICE_*`, `VLR*`, ...) fall back by prefix, anything else
goes to **Other** so nothing disappears.

## Outcome of a download (per package)

| Label | Cause in the tool's output | Meaning |
|---|---|---|
| ✓ Downloaded | `SUCCESS` / `ALREADY_DOWNLOADED` | on disk |
| Licensing Missing | depot `403 Forbidden / Access forbidden: insufficient permission` (vdt.log), registry `DENIED` / `UNAUTHORIZED` | Broadcom refuses it to this activation code |
| Not published by Broadcom | registry `MANIFEST_UNKNOWN` / `NAME_UNKNOWN` | the image named in the release manifest is not in Broadcom's registry. Happens to entitled packages too (Contour, Harbor, VKS — part of VCF *and* VVF), so it is **not** a licence answer |
| Failed | anything else (network, disk, TLS, timeouts, checksums) | a real error |

A run whose only failures are *Licensing Missing* or *Not published* counts as done: nothing on the server can fix them.
