# VCF Download Wizzard

**by [ICTBIT](https://www.ictbit.com) — Proprietary software, all rights reserved (see `LICENSE`).**

A cloud-native web GUI that drives the Broadcom **VCF Download Tool** (`vcf-download-tool`) on a remote
VM over SSH. You don't need the CLI: the wizard connects, finds the tool, handles depot authentication,
lists available downloads, runs downloads as background jobs, and can publish the depot as an
HTTPS offline depot for VCF.

```
 Browser ──HTTPS──▶ Ingress (MicroK8s) ──▶ VCF Download Wizzard pod ──SSH──▶ Depot VM
                                            (FastAPI, in-memory sessions)     └─ vcf-download-tool
                                                                              └─ depot store (+ nginx)
```

## Features

| Step | What the GUI does |
|---|---|
| 1. Connect | VM IP / port / user + password **or** private key. Checks the host-key fingerprint first (trust-on-first-use). Credentials are **never stored**. |
| 2. Download Tool | You enter the tool folder (or browse to it, upload the `.tar.gz`, or extract an archive already on the VM). Detects the version and sets the CEIP choice so the tool never stops at a prompt. |
| 3. Authentication | Runs `configuration generate --software-depot-id`, shows the **Software Depot ID**, and walks you through registering it at **vcf.broadcom.com → Software Depot Registrations → New Registration**. Takes the **activation code** (or a legacy download token) into memory and checks it against Broadcom. |
| 4. Depot & Proxy | Creates the depot store (with sudo if needed), shows disk usage, proxy settings, and imports a proxy CA into the tool's JRE (keytool). |
| 5. Available Downloads | Lists **binaries / artifacts / releases** with every filter in a sortable, filterable table. You tick bundles and click **Download selected**. Also covers ESX (platform enable/disable, custom depot URLs, download, metadata) and VCF metadata. |
| 6. Jobs | Long commands run **detached on the VM** (`setsid`), so they keep going after browser closes, pod restarts or SSH drops. Live log, progress, cancel. |
| 7. Depot Web Server | Installs and configures **nginx** as the VCF offline depot (HTTPS + basic auth / HTTPS / HTTP) following Broadcom's layout. Gives you the URL, user and certificate to enter in VCF Installer / VCF Operations / SDDC Manager. |
| All Commands | A form for **every** `vcf-download-tool` command and option (binaries, artifacts, metadata, releases, esx, depot, configuration). |
| Live --help | Reads `--help` from the tool **installed on the VM** and builds a form from it, so options added in newer tool builds still work. |
| Tool Logs | Tail of `logs/*.log` (e.g. `esximage.log`). |

## Security model

* **VM credentials** go into the SSH handshake and are then discarded. The password is kept in
  memory for `sudo` only if you tick the box. Nothing is written to disk, logs, ConfigMaps or Secrets.
* **Activation code / token / proxy / SDDC / Ops passwords** stay in process memory for the browser
  session. The tool only accepts these as files, so for each run they are written to a `0700` directory
  on the VM with `0600` files, and deleted as soon as the command ends (also on cancel). On every login,
  any leftovers from interrupted runs are purged.
* Sessions: random 256-bit ID in an `HttpOnly; SameSite=Strict; Secure` cookie, 30 min idle timeout.
  All secrets are wiped on logout, timeout or pod shutdown.
* Every value is validated (enums, version syntax, absolute paths, no control characters). Commands run as
  an argv list with `shlex` quoting, so nothing you type is pasted into a shell unquoted.
* Anti-CSRF header on all mutating API calls; strict CSP (`self` only); `X-Frame-Options: DENY`.
* Pod: non-root (uid 10001), read-only root FS, all capabilities dropped, seccomp `RuntimeDefault`,
  no service-account token, NetworkPolicy (ingress only from the ingress controller; egress only DNS + SSH).
* Audit log (stdout) records who ran what; secrets are never logged.
* Only non-secret preferences (tool folder, depot store, proxy host/user, CEIP, depot-web settings) are
  saved, in `~/.vcf-wizzard/settings.json` (`0600`) on the VM.

## Deploy on MicroK8s (this machine)

```bash
./scripts/install-microk8s.sh   # once: MicroK8s + dns, hostpath-storage, registry, ingress + docker
./scripts/deploy.sh             # build → push to localhost:32000 → TLS secret → kustomize apply → smoke test
```

Open **https://vcf-wizzard.local** (`deploy.sh` adds the `/etc/hosts` entry on this machine; on other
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
