# VCF Download Wizard

**by [ICTBIT](https://www.ictbit.com) — Proprietary software, all rights reserved (see `LICENSE`).**

A cloud-native web GUI that drives the Broadcom **VCF Download Tool** (`vcf-download-tool`) on a remote
VM over SSH. You don't need the CLI: the wizard connects, finds the tool, handles depot authentication,
lists available downloads, runs downloads as background jobs, and can publish the depot as an
HTTPS offline depot for VCF.

```
 Browser ──HTTPS──▶ Ingress (MicroK8s) ──▶ VCF Download Wizard pod ──SSH──▶ Depot VM
                                            (FastAPI, in-memory sessions)     └─ vcf-download-tool
                                                                              └─ depot store (+ nginx)
```

## Features

Start by picking a task, then a server (saved servers are remembered, with optional names):

| Task | Where | Steps |
|---|---|---|
| **Download VCF binaries** | server with internet | Download tool → Broadcom access → Download folder (default `/var/www/html`) → Choose downloads (tick several kinds; already-downloaded items are marked) → Progress |
| **Export as a zip** | server with the downloads | Folder + zip path (+ Apache packages for an offline install) → Progress → download link / scp hint |
| **Set up an offline repository** | air-gapped server | Depot files (zip on the server, upload, or an existing folder) → Web server (name, IP, login mode) → Publish (installs Apache offline, unpacks, HTTPS + basic auth, self-test, certificate) |

**Depot inventory** (📦 Inventory): every package (component + version) in the depot, and cleanup of old packages
by rules you set — keep the newest N versions, keep whole VCF releases, protect recent downloads, pin packages.

**Server storage** (💾 Storage): free space per filesystem, disk space not in use yet, Refresh, online
**Expand** (no reboot) and a rescan after you enlarge the virtual disk in vSphere.

Air-gapped flow: **Download → Export as a zip → carry the zip in → Set up an offline repository.**

Everything long runs as a detached job on the server with live progress; you can close the browser.
Returning users only type their server password; everything else is remembered on the wizard's server.

**Expert tools** menu: download history, a form for **every** `vcf-download-tool` command and option,
live `--help` forms built from the tool on your VM, and the tool's log files (`log/vdt.log`).

## Security model

* **VM credentials** go into the SSH handshake and are then discarded. The password is kept in
  memory for `sudo` only if you tick the box. It is never written to disk, logs, ConfigMaps or Secrets.
* **Server-side memory** (`$DATA_DIR/profiles.json`, `0600`, on a PersistentVolume) keeps per VM + user:
  address, port, user name, trusted host key, tool folder, download folder, proxy host/user, CEIP choice,
  depot-web settings and the wizard's UI state. This is so you don't re-enter parameters after a
  browser or pod restart.
* **Activation code**: kept only if *Remember it* is ticked, encrypted with Fernet (AES-128-CBC + HMAC)
  using `VCFW_SECRET_KEY` (a Kubernetes Secret generated once by `deploy.sh`). It is released only after a
  successful SSH login as the same VM user. *Forget code* removes it.
* **Proxy / SDDC / Ops passwords** stay in process memory for the browser session.
* The tool only accepts secrets as files, so for each run they are written to a `0700` directory on the
  VM with `0600` files and deleted as soon as the command ends (also on cancel). Leftovers from
  interrupted runs are purged at login.
* Sessions: random 256-bit ID in an `HttpOnly; SameSite=Strict; Secure` cookie, 30 min idle timeout.
* Every value is validated (enums, version syntax, absolute paths, no control characters). Commands run as
  an argv list with `shlex` quoting, so nothing you type is pasted into a shell unquoted.
* Anti-CSRF header on all mutating API calls; strict CSP (`self` only); `X-Frame-Options: DENY`.
* Pod: non-root (uid 10001), read-only root FS, all capabilities dropped, seccomp `RuntimeDefault`,
  no service-account token, NetworkPolicy (ingress only from the ingress controller; egress only DNS + SSH).
* Audit log (stdout) records who ran what; secrets are never logged.

## Deploy on MicroK8s (this machine)

```bash
./scripts/install-microk8s.sh   # once: MicroK8s + dns, hostpath-storage, registry, ingress + docker
./scripts/deploy.sh             # build → push to localhost:32000 → TLS secret → kustomize apply → smoke test
```

Open **https://vcf-wizard.local** (`deploy.sh` adds the `/etc/hosts` entry on this machine; on other
workstations, add a DNS record or hosts entry pointing to this machine's IP). The certificate is self-signed.
Use `REGENERATE_CERT=1`, or drop your own `deploy/tls/tls.crt` and `tls.key` in place.

Settings: `HOST=` (ingress host name), `TAG=`, `NODE_IP=`.

The deployment runs **one replica** with the `Recreate` strategy on purpose: SSH sessions and in-memory
credentials live inside the pod. Downloads are unaffected by restarts because they run on the VM.

## Development

```bash
~/.local/bin/uv venv -p 3.12 .venv && ~/.local/bin/uv pip install -p .venv -r requirements-dev.txt
./scripts/test.sh                                         # unit + API tests (fake vcf-download-tool)
COOKIE_SECURE=false .venv/bin/uvicorn app.main:app --port 8088
```

Layout:

```
app/main.py            FastAPI app, API, security middleware
app/remote.py          SSH (paramiko) + local backends, host-key pinning
app/tool.py            tool discovery, sync runs, detached jobs, depot usage, help walking
app/depot_web.py       nginx offline-depot config + setup script (apt / tdnf / dnf)
app/vcfdt/catalog.py   every vcf-download-tool command & option (Broadcom 9.1.x reference)
app/vcfdt/builder.py   values → validated argv; secrets → temp files
app/vcfdt/parsers.py   --help, tables, depot ID, version parsing
app/static/            branded UI (no build step, no external assets)
deploy/k8s/            Namespace, ConfigMap, Deployment, Service, Ingress, NetworkPolicy (kustomize)
docs/vcfdt-reference/  Broadcom command reference snapshots used to build the catalog
tests/                 pytest suite incl. a fake vcf-download-tool
```

## Connecting VCF to the offline depot

After step 7, enter the depot URL, user and password in:

* **VCF Installer**: Depot Settings and Binary Management → Offline Depot.
* **VCF Operations 9.x**: Fleet Management → Lifecycle → Depot configuration → Offline Depot.
* **SDDC Manager 5.2**: Administration → Depot Settings → Offline Depot.

If you used the self-signed certificate, import it into the appliance trust store, or replace it with a
CA-signed certificate on the Depot Web Server page.

---
© 2026 ICTBIT · HaMelacha St 16, Rosh Haayin, Israel · Service@ictbit.com · https://www.ictbit.com
VMware, VCF, vSphere and ESX are trademarks of Broadcom Inc.