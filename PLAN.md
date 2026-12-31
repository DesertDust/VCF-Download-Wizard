# VCF Download Wizzard — Delivery plan (ICTBIT)

Status legend: [x] done · [~] blocked on environment · [ ] open

1. Repository and project hygiene
   [x] Local git repository at /home/hermes/VCF-Download-Wizzard, committed in stages
   [x] Proprietary ICTBIT LICENSE, README, CHANGELOG, .gitignore (secrets/TLS excluded)
   [x] Git push deploy key generated (~/.ssh/vcf_wizzard_deploy); repo configured to use it
   [ ] Remote URL (waiting for the repository to be created and the deploy key to be added)

2. Architecture (cloud native)
   [x] FastAPI backend, paramiko SSH, stateless container (non-secret prefs live on the VM)
   [x] 12-factor configuration through env/ConfigMap; health and readiness endpoints
   [x] In-memory sessions only; credentials never persisted; secrets go to 0600 temp files and are purged
   [x] Long jobs run detached on the VM (setsid) and survive pod or browser restarts
   [x] Container: non-root, read-only rootfs, no capabilities, seccomp
   [x] K8s: Namespace (PSA restricted), ConfigMap, Deployment (1 replica, Recreate), Service,
       TLS Ingress, NetworkPolicy, kustomize

3. Wizard features
   [x] Connect: host-key TOFU check, password or key, optional in-memory sudo password
   [x] Tool: locate/browse, upload the archive, extract, version detection, CEIP
   [x] Authentication: software depot ID + Broadcom registration steps, activation code/token, verify
   [x] Depot: create the store (sudo fallback), usage, proxy settings, proxy CA import into the JRE
   [x] Available downloads: binaries/artifacts list with all filters, selectable table, download selected or all
   [x] Releases, ESX (config get/enable/disable/add-url/remove-url, download, metadata), metadata
   [x] Jobs: list, live log, progress, cancel, delete
   [x] Offline depot web server: nginx with HTTPS+basic / HTTPS / HTTP, self-signed or custom cert,
       firewall, connection instructions for VCF Installer / VCF Ops / SDDC Manager
   [x] All commands: form for every command/option in Broadcom's 9.1.x reference
   [x] Live --help: dynamic forms from the installed tool build (future options)
   [x] Tool logs viewer

4. Quality
   [x] pytest suite (builder, parsers, tool/jobs with a fake tool, depot web, API)
   [x] Real-SSH end-to-end run through the UI against localhost (fake tool)
   [x] Code review pass
   [~] End-to-end against offline-depot VM 10.60.7.247 (SSH port closed; key not installed)

5. Deployment on this machine
   [~] MicroK8s + addons + docker (needs passwordless sudo for user hermes)
   [~] Build, push, deploy, smoke test at https://vcf-wizzard.local
