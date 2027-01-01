# Changelog

## 1.6.0 — 2027-01-01
- **Fix: the version picker was empty.** `releases list` prints the versions as plain lines, not as a table, so the
  Wizard found none and fell back to a text box. New `GET /api/releases` reads both forms, sorts newest first and
  caches the answer for 30 minutes. If Broadcom cannot be asked, the picker says why and offers “Try again”.
- **Export: include the VCF Download Tool** (optional). Packs the tool's original .tar.gz when it is next to the tool,
  otherwise the tool folder without its logs, under `_vcfw/vcf-download-tool/` — never unpacked into the depot.
- **Deploy from a .sh, without the Wizard.** Export can save `<zip>-setup.sh` next to the zip (and a copy inside it);
  the “Set up the web server” page has “Download as .sh”, pre-filled with the form. `sudo bash …-setup.sh` asks for
  what is missing (or takes `--zip --server-name --ip --mode --user --password-file --port --cert --key --tool-dir
  --yes`; `--dry-run` prints the steps). It runs exactly the same setup as “Install & publish” (the setup code travels
  inside the script). Passwords and keys are never written into the script.

## 1.5.1 — 2027-01-01
- **Versions is a multi-select dropdown**, sorted newest first by version number (9.1.10.0 above 9.1.2.0), newest
  marked. Quick picks: Newest, Newest of each minor, None. Several versions are listed in one go and merged: a package
  shared by them appears once, and a Release column says which versions it belongs to. If Broadcom does not answer
  for one version, the others are still listed with a warning. Without a releases list, the text box takes a
  comma-separated list.

## 1.5.0 — 2027-01-01
- **Categorized by licence, then by solution** (see docs/categorization.md). "2. Your licence": VCF or VVF plus the
  add-ons you own (Avi Load Balancer, Data Services Manager, Live Recovery). "3. Solutions to download": Platform,
  Operations & fleet, Networks & HCX, Automation & VCF services, Supervisor & VKS, Kubernetes releases, Private AI
  and the add-ons. Solutions outside the licence are greyed out with the reason ("Needs VCF", "Tick the DSM add-on").
  The component → licence mapping follows Broadcom's VCF 9.1.2 Bill of Materials; all 65 components are mapped.
- Lists gain a **Licence** column (VCF & VVF / VCF / Add-on) and say how many packages are hidden and why.
- **Fix**: `MANIFEST_UNKNOWN` from Broadcom's registry is no longer called "Licensing Missing". It also hits packages
  that are part of every licence (Contour, Harbor, VKS), so it now shows as **Not published by Broadcom**. Only depot
  403 / registry DENIED / UNAUTHORIZED count as Licensing Missing. Both still let the job finish as Done.
- Product (VCF/VVF) moved from the version row into the licence card.

## 1.4.0 — 2027-01-01
- **Solutions you are licensed for**: pick what to download by licence — VCF/VVF platform, Logs/Networks/HCX,
  VCF Automation & services, VKS, VKR, PAIS, DSM, AVI (Avi Load Balancer, `NSX_ALB`), Live Recovery. Only packages of
  the ticked solutions are listed, counted in the size estimate and downloaded; each list says how many were hidden.
  Every solution shows its package count, how many are downloaded and how many were Licensing Missing last time.
  Quick picks: "VCF licence", "Everything", "Skip Licensing Missing". The choice is remembered.
- New "Solution" column in the download lists. Unknown components go to "Other" so nothing disappears silently.
- Hints when a picked solution lives only in Workload artifacts, or when AVI is hidden by "only what the VCF
  Installer needs".

## 1.3.3 — 2027-01-01
- Packages that did download in a job that failed overall (e.g. all VKRs next to refused DSM/Supervisor services)
  now show as **✓ Downloaded** in Choose downloads instead of being offered again.
- A job whose later parts were skipped by an older Wizard (ESX patches, metadata) says so, with what to do.

## 1.3.2 — 2027-01-01
- **Licensing Missing**: packages Broadcom does not give to your activation code are no longer reported as download
  errors. Each one is listed by name, component and version with a "Licensing Missing" badge. Detected from the depot's
  `403 Forbidden / Access forbidden` (vdt.log) and the registry's `MANIFEST_UNKNOWN / DENIED / UNAUTHORIZED` answers
  for OCI images. A download that failed *only* for these counts as **Done**. Real errors (network, disk, timeouts...)
  are still shown as failed, package by package.
- "Choose downloads" marks packages refused last time as **Licensing Missing** and does not preselect them (tick to
  try again after the entitlement was added). They are not counted as downloaded.
- A multi-part download keeps going when one part fails: ESX patches and metadata are no longer skipped because an
  artifact was refused.

## 1.3.1 — 2027-01-01
- **How big is this download?** Before you start: size per kind (installation, upgrade, artifacts), items shared
  between lists counted once ("included above"), already-downloaded items skipped, the total, and whether it fits in
  the free space of the download folder — with links to expand the disk or clean up old packages when it doesn't.
  ESX patches and metadata are shown as "size not known yet" (Broadcom does not publish it in advance).
- **Progress in GB**: "12.3 GB of about 42 GB downloaded · 35 MB/s · about 18 min left · free on disk", measured from
  the growth of the download folder; warns when the rest will not fit.
- Fixed: "already downloaded" counted bundles from earlier downloads into a *different* folder.

## 1.3.0 — 2026-12-31
- **Depot inventory** (📦 Inventory in the header): every component in the depot with its versions, builds, files,
  size and download date; support files (manifests) and tool-managed sections (metadata, vSAN HCL, ESX patch store)
  are shown but never cleaned.
- **Cleanup of old packages** with rules saved per server:
  keep the newest N versions of each component (default 2) · never remove downloads younger than N days (default 14)
  · always keep everything in chosen VCF releases (looked up with `binaries list --vcf-version X --latest=false`,
  all patch levels) · never clean chosen components · remove incomplete downloads (not while a download runs) ·
  📌 pin single packages. The rules preselect; you tick/untick, then one "Remove N packages · frees X GB".
  Packages with a known bundle ID are removed with the tool's own `binaries cleanup --id=…`; the rest by deleting
  the files. Bundle IDs are learned automatically from every list you run.
- **Server storage** (see 1.2.0 notes below) and the Wizzard → Wizard rename ship in this release.

## 1.2.0 — 2026-12-31
- Start screen with three tasks: **Download VCF binaries**, **Export as a zip**, **Set up an offline repository**.
- Server picker: saved servers (with optional names), switch server, forget server.
- Fixed: vcf-download-tool 9.1.2 prints borderless `ID | Component | …` tables; they were not recognised, so the
  wizard showed "nothing available". The test tool now prints the exact 9.1.2 format.
- Choose downloads: tick several kinds at once (installation + upgrade + artifacts + ESX + metadata); everything
  runs as one job, step by step. "Already downloaded" inventory; items you have are marked and unticked.
- Export: packs a folder (default /var/www/html) into one zip (zip64, stored, progress) with an optional bundle of
  Apache packages for an offline install; download the zip in the browser or copy it with scp.
- Offline repository: zip on the server / upload (streamed, no size limit in the pod) / existing folder;
  installs Apache (offline from the bundle, else apt/dnf), unpacks safely (zip-slip check, disk-space check),
  HTTPS + basic auth on PROD/COMP and PROD/metadata, 80→443 redirect, self-test, certificate download.
  Detects ports held by Kubernetes ingress (hostPort) and refuses to run on a broken dpkg state.
- **Server storage** (💾 Storage in the header, and a "Disk space for …" card on the download-folder, export and
  web-server steps): free/used/total per filesystem, unallocated disk space, unused disks, ↻ Refresh, and
  **Expand** — grows a filesystem online into free disk space (growpart → resize2fs / xfs_growfs / btrfs, or
  growpart → pvresize → lvextend -r for LVM). "I enlarged the disk — rescan" makes the kernel see a disk that was
  enlarged in vSphere. Warns when a folder is on tmpfs (in-memory).
- Static files revalidate (`Cache-Control: no-cache`) so a redeploy is picked up without a hard refresh.
- Clean light theme.
- Renamed: "Wizzard" → **VCF Download Wizard** everywhere (repo `vcf-download-wizard`, Kubernetes namespace
  `vcf-download-wizard`, host name `vcf-wizard.local`, VM work folder `~/.vcf-wizard`, header `X-Wizard`).
  Upgrades migrate automatically: the encryption key and saved servers move to the new namespace (old one is
  removed), `~/.vcf-wizzard` on each VM is moved on first login and left as a symlink, and the certificate is
  re-issued for the new host name.
- Fixed: fast jobs were sometimes reported as "lost" (status race).

## 1.1.0 — 2026-12-31
- New UI: a simple 7-step wizard (stepper, one main action per step, Back/Continue, resume where you left off,
  mobile layout). Expert screens moved into one *Expert tools* menu.
- Wizard memory on the server (PersistentVolume): VM, user, host key, folders, proxy, CEIP, UI choices.
  Returning users only type the VM password. Optional encrypted activation code (Fernet, key in a K8s Secret).
- Fixed: real tool 9.1.2 stopped at `Do you want to enable CEIP(Y/N)?` (`NoSuchElementException`). The
  CEIP choice is now always stored in the tool before any run.
- Fixed: the Software Depot ID is read with `configuration get --software-depot-id`; the wizard never answers
  the 9.1.2 "regenerate ID" prompt (which would invalidate the activation code). Direct registration link.
- Fixed: picking the tool `.tar.gz` extracts it next to the archive; upload goes to the tool folder;
  the file dialog no longer greys out `.tar.gz`.
- Plain-language hints for common tool errors (CEIP, bad activation code, no internet, disk full, permissions).
- Tool logs found in the 9.1.2 layout (`log/vdt.log`).

## 1.0.0 — 2026-12-31
- First release of VCF Download Wizard (ICTBIT).
- Guided wizard: connect, tool, authentication (software depot ID and activation code), depot and proxy,
  available downloads, jobs, offline depot web server.
- Forms for every vcf-download-tool 9.1.x command and option, plus live `--help` forms.
- Cloud-native packaging for MicroK8s (Dockerfile, kustomize manifests, install/deploy scripts).