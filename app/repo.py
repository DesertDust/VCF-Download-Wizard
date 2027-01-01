"""Air-gapped VCF offline depot: export a depot folder as a zip, import it on another server and publish it
with Apache (VCF 9.1 "Set Up an Offline Depot Web Server" layout).

- Export runs as the SSH user and needs only python3 (no zip/unzip packages). It can bundle Apache's
  .deb packages (apt-get download) so the air-gapped server can install Apache without internet.
- Import/publish runs with sudo: installs Apache (from the bundled .debs, else apt/dnf), extracts the zip
  into the web root (zip-slip safe, progress), configures HTTPS + basic auth on PROD/COMP and PROD/metadata.
Everything streams progress lines ("Progress: 42% ...") so the wizard can show a progress bar.
"""
from __future__ import annotations

import base64
import ipaddress
import re
import shlex
from dataclasses import dataclass

MODES = ("https-basic", "https", "http")
CONF_DIR = "/etc/vcf-depot"
_HOST = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")
_PATH = re.compile(r"^/[A-Za-z0-9._/+@ -]*$")
_USER = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_FORBIDDEN = {"/", "/etc", "/usr", "/root", "/bin", "/sbin", "/boot", "/dev", "/proc", "/sys", "/var", "/home"}
q = shlex.quote


class RepoError(ValueError):
    pass


def check_path(p: str | None, what: str) -> str:
    if not p or not _PATH.match(p) or ".." in p.split("/"):
        raise RepoError(f"{what} must be an absolute path (letters, digits, space . _ - + @ /)")
    if p.rstrip("/") in _FORBIDDEN or p == "/":
        raise RepoError(f"{what} cannot be {p}")
    return p.rstrip("/") or "/"


@dataclass
class RepoConfig:
    server_name: str
    ip: str
    web_root: str = "/var/www/html"
    mode: str = "https-basic"
    username: str = "vcfdepot"
    zip_path: str | None = None
    port: int | None = None
    custom_cert: bool = False

    def validate(self) -> None:
        if not _HOST.match(self.server_name or ""):
            raise RepoError("server name must be a valid FQDN, host name or IP")
        try:
            ipaddress.ip_address(self.ip)
        except ValueError as exc:
            raise RepoError("IP address is invalid") from exc
        check_path(self.web_root, "web folder")
        if self.zip_path is not None:
            check_path(self.zip_path, "zip file")
            if not self.zip_path.lower().endswith(".zip"):
                raise RepoError("the export file must be a .zip")
        if self.mode not in MODES:
            raise RepoError(f"mode must be one of {', '.join(MODES)}")
        if self.mode == "https-basic" and not _USER.match(self.username or ""):
            raise RepoError("user name may contain letters, digits, . _ -")
        if self.port is not None and not (1 <= int(self.port) <= 65535):
            raise RepoError("invalid port")

    @property
    def effective_port(self) -> int:
        return int(self.port or (80 if self.mode == "http" else 443))

    @property
    def url(self) -> str:
        scheme = "http" if self.mode == "http" else "https"
        port = "" if self.effective_port == (80 if scheme == "http" else 443) else f":{self.effective_port}"
        return f"{scheme}://{self.server_name}{port}"


# ---------------------------------------------------------------------------------------------- python helpers
_PY_COMMON = r'''
import os, sys, time, json, zipfile, shutil
def human(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.1f} {u}" if u != "B" else f"{n} B"
        n /= 1024
class Progress:
    def __init__(self, total_bytes, total_files):
        self.tb, self.tf, self.b, self.f, self.last, self.lp = max(total_bytes, 1), total_files, 0, 0, 0.0, -1
    def add(self, nbytes=0, nfiles=0, force=False):
        self.b += nbytes; self.f += nfiles
        pct = int(100 * self.b / self.tb)
        now = time.time()
        if force or pct != self.lp and now - self.last > 2 or now - self.last > 15:
            print(f"Progress: {pct}% ({human(self.b)} of {human(self.tb)}, {self.f} of {self.tf} files)", flush=True)
            self.last, self.lp = now, pct
'''

_PY_EXPORT = _PY_COMMON + r'''
src, out, debs = os.environ["SRC"], os.environ["OUT"], os.environ.get("DEBS", "")
tool, setup = os.environ.get("TOOL", ""), os.environ.get("SETUP", "")
files, total = [], 0
for root, dirs, names in os.walk(src):
    dirs.sort()
    for n in sorted(names):
        p = os.path.join(root, n)
        if os.path.islink(p) or not os.path.isfile(p):
            continue
        files.append(p); total += os.path.getsize(p)
extra = []
if debs and os.path.isdir(debs):
    extra = sorted(os.path.join(debs, n) for n in os.listdir(debs) if n.endswith(".deb"))
    total += sum(os.path.getsize(p) for p in extra)
# the VCF Download Tool: the original tarball when it is next to the tool, else the unpacked folder (no logs)
tool_files = []
if tool and os.path.isdir(tool):
    tars = sorted((os.path.join(tool, n) for n in os.listdir(tool)
                   if n.startswith("vcf-download-tool") and n.endswith((".tar.gz", ".tgz", ".zip"))), key=os.path.getmtime)
    if tars:
        tool_files = [(tars[-1], "_vcfw/vcf-download-tool/" + os.path.basename(tars[-1]))]
    else:
        base = os.path.basename(tool.rstrip("/")) or "vcf-download-tool"
        for root, dirs, names in os.walk(tool):
            dirs[:] = sorted(d for d in dirs if not (root == tool and d in ("log", "logs", "tmp")))
            for n in sorted(names):
                p = os.path.join(root, n)
                if os.path.isfile(p) and not os.path.islink(p):
                    tool_files.append((p, f"_vcfw/vcf-download-tool/{base}/" + os.path.relpath(p, tool)))
    t_bytes = sum(os.path.getsize(p) for p, _ in tool_files)
    total += t_bytes
    print(f"Including the VCF Download Tool ({len(tool_files)} file{'s' if len(tool_files) != 1 else ''}, {human(t_bytes)})", flush=True)
elif tool:
    print(f"WARNING: VCF Download Tool folder {tool} not found - not included", flush=True)
if setup and os.path.isfile(setup):
    extra_setup = [(setup, "_vcfw/setup-offline-depot.sh")]
    total += os.path.getsize(setup)
else:
    extra_setup = []
print(f"Exporting {len(files)} files ({human(total)}) from {src}", flush=True)
osr = {}
try:
    for line in open("/etc/os-release"):
        if "=" in line:
            k, v = line.rstrip().split("=", 1); osr[k] = v.strip('"')
except OSError:
    pass
manifest = {"tool": "VCF Download Wizard (ICTBIT)", "source": src, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "files": len(files), "bytes": total, "os_id": osr.get("ID"), "os_version": osr.get("VERSION_ID"),
            "apache_debs": [os.path.basename(p) for p in extra],
            "download_tool": tool_files[0][1].split("/")[2] if tool_files else None,
            "setup_script": "_vcfw/setup-offline-depot.sh" if extra_setup else None}
prog = Progress(total, len(files) + len(extra) + len(tool_files) + len(extra_setup))
tmp = out + ".partial"
# ZIP_STORED: VCF binaries are already compressed; storing is as fast as the disk and works for any size (zip64)
with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
    def put(path, arc):
        zi = zipfile.ZipInfo.from_file(path, arc)
        zi.compress_type = zipfile.ZIP_STORED
        with open(path, "rb") as fi, z.open(zi, "w", force_zip64=True) as fo:
            while True:
                buf = fi.read(8 * 1024 * 1024)
                if not buf:
                    break
                fo.write(buf); prog.add(len(buf))
        prog.add(nfiles=1)
    for p in files:
        put(p, os.path.relpath(p, src))
    for p in extra:
        put(p, "_vcfw/apache-debs/" + os.path.basename(p))
    for p, arc in tool_files + extra_setup:
        put(p, arc)
    z.writestr("_vcfw/export.json", json.dumps(manifest, indent=2))
os.replace(tmp, out)
prog.add(force=True)
print(f"EXPORT_ZIP={out}")
print(f"EXPORT_BYTES={os.path.getsize(out)}")
if setup:
    print(f"SETUP_SH={setup}")
'''

_PY_EXTRACT = _PY_COMMON + r'''
zp, dest, only = os.environ["ZIP"], os.environ["DEST"], os.environ.get("ONLY", "")
dest_real = os.path.realpath(dest)
with zipfile.ZipFile(zp) as z:
    members = []
    for zi in z.infolist():
        name = zi.filename
        if only:
            if not name.startswith(only) or name.endswith("/"):
                continue
            target = os.path.join(dest_real, os.path.basename(name))
        else:
            if name.startswith("_vcfw/"):
                continue
            target = os.path.realpath(os.path.join(dest_real, name))
            if os.path.isabs(name) or not (target == dest_real or target.startswith(dest_real + os.sep)):
                print(f"ERROR: unsafe path in zip, refusing to extract: {name}", flush=True)
                sys.exit(3)
        members.append((zi, target))
    total = sum(zi.file_size for zi, _ in members)
    st = shutil.disk_usage(dest_real if os.path.isdir(dest_real) else os.path.dirname(dest_real))
    if not only and st.free < total:
        print(f"ERROR: not enough disk space in {dest}: need {human(total)}, free {human(st.free)}", flush=True)
        sys.exit(4)
    if not only:
        print(f"Extracting {len(members)} files ({human(total)}) into {dest}", flush=True)
    prog = Progress(total, len(members))
    for zi, target in members:
        if zi.is_dir():
            os.makedirs(target, exist_ok=True); prog.add(nfiles=1); continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with z.open(zi) as fi, open(target + ".vcfw-part", "wb") as fo:
            while True:
                buf = fi.read(8 * 1024 * 1024)
                if not buf:
                    break
                fo.write(buf)
                if not only:
                    prog.add(len(buf))
        os.replace(target + ".vcfw-part", target)
        if not only:
            prog.add(nfiles=1)
    if not only:
        prog.add(force=True)
        print("Extracted.", flush=True)
'''


def _py(code: str, env: dict[str, str]) -> str:
    """Run python3 with env vars. A value of exactly "$NAME" passes that shell variable through (expanded)."""
    assigns = " ".join(f'{k}="{v}"' if re.fullmatch(r"\$[A-Z_]+", v) else f"{k}={q(v)}" for k, v in env.items())
    return f"env {assigns} python3 - <<'VCFW_PY'\n{code}\nVCFW_PY"


# ---------------------------------------------------------------------------------------------- export
def setup_sh_path(out_zip: str) -> str:
    """The standalone setup script saved next to an export: /x/vcf-depot.zip -> /x/vcf-depot-setup.sh"""
    return re.sub(r"(?i)\.zip$", "", out_zip) + "-setup.sh"


def render_export_script(source: str, out_zip: str, include_apache: bool = False, tool_root: str | None = None,
                         setup_script: str | None = None) -> str:
    """tool_root: also pack the VCF Download Tool. setup_script: a standalone setup .sh (render_setup_sh) saved next
    to the zip and inside it (_vcfw/setup-offline-depot.sh)."""
    src = check_path(source, "folder to export")
    out = check_path(out_zip, "zip file")
    if not out.lower().endswith(".zip"):
        raise RepoError("the export file must end with .zip")
    tool = check_path(tool_root, "download tool folder") if tool_root else ""
    setup_block, setup_path = "", ""
    if setup_script:
        if re.search(r"(?m)^VCFW_SETUP_EOF$", setup_script):
            raise RepoError("setup script contains the heredoc marker")
        setup_path = setup_sh_path(out)
        setup_block = (f"SETUP_SH={q(setup_path)}\necho \"Writing the setup script $SETUP_SH\"\n"
                       f"cat > \"$SETUP_SH\" <<'VCFW_SETUP_EOF'\n{setup_script.rstrip(chr(10))}\nVCFW_SETUP_EOF\n"
                       "chmod 0755 \"$SETUP_SH\"\n")
    debs_block = ""
    if include_apache:
        debs_block = r'''
DEBS="$JOBDIR/apache-debs"
if command -v apt-get >/dev/null 2>&1; then
  echo "Downloading Apache packages for an offline install on the air-gapped server"
  mkdir -p "$DEBS/partial"; : > "$JOBDIR/empty-status"
  # Resolve exactly like 'apt-get install apache2' would on an EMPTY system: full dependency closure, alternatives
  # picked by apt (debconf, not cdebconf), native architecture only (multiarch hosts must not pull :i386).
  if apt-get install --download-only -y -q --no-install-recommends \
       -o Dir::State::status="$JOBDIR/empty-status" -o Dir::Cache::archives="$DEBS" -o Debug::NoLocking=1 \
       -o APT::Architectures="$(dpkg --print-architecture)" apache2 apache2-utils ssl-cert >"$JOBDIR/apt-download.log" 2>&1; then
    rm -rf "$DEBS/partial" "$DEBS/lock"
    echo "Bundled $(ls -1 "$DEBS"/*.deb 2>/dev/null | wc -l) packages ($(du -sh "$DEBS" | cut -f1)) for $(. /etc/os-release; echo "$PRETTY_NAME") $(dpkg --print-architecture)"
  else
    tail -5 "$JOBDIR/apt-download.log"
    echo "WARNING: could not download the Apache packages - the zip will not include them"
    rm -rf "$DEBS"; DEBS=""
  fi
else
  echo "WARNING: not a Debian/Ubuntu system - Apache packages are not bundled"
fi
'''
    return f"""#!/bin/bash
# VCF Download Wizard - export a depot folder as a zip (ICTBIT)
set -euo pipefail
SRC={q(src)}
OUT={q(out)}
DEBS=""
command -v python3 >/dev/null || {{ echo "ERROR: python3 is required on this server"; exit 2; }}
[ -d "$SRC" ] || {{ echo "ERROR: folder $SRC does not exist"; exit 2; }}
mkdir -p "$(dirname "$OUT")"
SRC_REAL=$(realpath "$SRC"); OUT_DIR_REAL=$(realpath "$(dirname "$OUT")")
case "$OUT_DIR_REAL/" in "$SRC_REAL"/*) echo "ERROR: the zip cannot be saved inside the folder being exported"; exit 2;; esac
NEED=$(du -sk "$SRC" | awk '{{print $1}}')
TOOL_DIR={q(tool) if tool else '""'}
if [ -n "$TOOL_DIR" ] && [ -d "$TOOL_DIR" ]; then NEED=$((NEED + $(du -sk "$TOOL_DIR" | awk '{{print $1}}'))); fi
FREE=$(df -Pk "$OUT_DIR_REAL" | awk 'NR==2{{print $4}}')
if [ "$FREE" -lt "$NEED" ]; then
  echo "ERROR: not enough free space in $OUT_DIR_REAL: need $((NEED/1024)) MB, free $((FREE/1024)) MB"; exit 4
fi
{debs_block}
{setup_block}
{_py(_PY_EXPORT, {"SRC": src, "OUT": out, "DEBS": "$DEBS", "TOOL": tool, "SETUP": setup_path})}
"""


def render_extract_script(zip_path: str, dest: str) -> str:
    """Plain extraction (no web server) - used by the repo setup and testable without sudo."""
    zp = check_path(zip_path, "zip file")
    d = check_path(dest, "web folder")
    return f"""#!/bin/bash
set -euo pipefail
command -v python3 >/dev/null || {{ echo "ERROR: python3 is required on this server"; exit 2; }}
[ -f {q(zp)} ] || {{ echo "ERROR: {zp} not found"; exit 2; }}
mkdir -p {q(d)}
{_py(_PY_EXTRACT, {"ZIP": zp, "DEST": d})}
"""


# ---------------------------------------------------------------------------------------------- apache
def render_apache_conf(c: RepoConfig, log_dir: str = "/var/log/apache2") -> str:
    c.validate()
    root = c.web_root.rstrip("/")
    tls, auth, port = c.mode != "http", c.mode == "https-basic", c.effective_port
    L = ["# VCF offline depot - managed by VCF Download Wizard (ICTBIT). Manual edits will be overwritten."]
    if port not in (80, 443):
        L.append(f"Listen {port}")
    L += [f"<VirtualHost *:{port}>", f"    ServerName {c.server_name}", f"    ServerAlias {c.ip}",
          f'    DocumentRoot "{root}"']
    if tls:
        L += ["    SSLEngine on", f"    SSLCertificateFile {CONF_DIR}/server.crt",
              f"    SSLCertificateKeyFile {CONF_DIR}/server.key", "    SSLProtocol -all +TLSv1.2 +TLSv1.3",
              "    SSLHonorCipherOrder on"]
    L += [f"    ErrorLog {log_dir}/vcf-depot-error.log", f"    CustomLog {log_dir}/vcf-depot-access.log combined",
          f'    <Directory "{root}">', "        Options +Indexes +FollowSymLinks", "        AllowOverride None",
          "        Require all granted", "    </Directory>"]
    if auth:
        for d in ("PROD/COMP", "PROD/metadata"):
            L += [f'    <Directory "{root}/{d}">', "        AuthType Basic", '        AuthName "VCF Offline Depot"',
                  f"        AuthUserFile {CONF_DIR}/htpasswd", "        Require valid-user", "    </Directory>"]
        for d in ("PROD/vsan/hcl", "umds-patch-store"):
            L += [f'    <Directory "{root}/{d}">', "        Require all granted", "    </Directory>"]
    L += ["    # Needed only for VCF 5.1.0.0",
          f'    Alias /products/v1/bundles/lastupdatedtime "{root}/PROD/vsan/hcl/lastupdatedtime.json"',
          f'    Alias /products/v1/bundles/all "{root}/PROD/vsan/hcl/all.json"', "</VirtualHost>"]
    if tls and port == 443:
        L += ["<VirtualHost *:80>", f"    ServerName {c.server_name}", f"    ServerAlias {c.ip}",
              f"    Redirect permanent / https://{c.server_name}/", "</VirtualHost>"]
    return "\n".join(L) + "\n"


def render_repo_script(c: RepoConfig, secret_dir: str) -> str:
    """Bash script run with sudo on the (air-gapped) repo server."""
    c.validate()
    root = c.web_root.rstrip("/")
    sd = secret_dir.rstrip("/")

    def sec(name: str) -> str:   # "$SECRETS" (job env var) must expand; literal paths are quoted
        return f'"$SECRETS/{name}"' if sd == "$SECRETS" else q(f"{sd}/{name}")
    conf_deb = render_apache_conf(c, "/var/log/apache2")
    conf_rhel = render_apache_conf(c, "/var/log/httpd")
    port = c.effective_port
    zp = c.zip_path or ""
    offline_debs = ""
    extract = ""
    if zp:
        offline_debs = f"""
  if [ -n "$ZIP" ] && python3 -c 'import sys,zipfile; z=zipfile.ZipFile(sys.argv[1]); sys.exit(0 if any(n.startswith("_vcfw/apache-debs/") and n.endswith(".deb") for n in z.namelist()) else 1)' "$ZIP"; then
    log "Installing Apache from the packages bundled in the export (offline)"
    D=$(mktemp -d)
    {_py(_PY_EXTRACT, {"ZIP": zp, "DEST": "/tmp", "ONLY": "_vcfw/apache-debs/"}).replace('DEST=/tmp', 'DEST="$D"')}
    ARCH=$(dpkg --print-architecture); MISSING=""
    for f in "$D"/*.deb; do
      a=$(dpkg-deb -f "$f" Architecture); p=$(dpkg-deb -f "$f" Package)
      [ "$a" = "$ARCH" ] || [ "$a" = "all" ] || continue              # never foreign-arch packages
      dpkg-query -W -f='${{Status}}' "$p:$a" 2>/dev/null | grep -q "ok installed" && continue
      dpkg-query -W -f='${{Status}}' "$p" 2>/dev/null | grep -q "ok installed" && continue
      MISSING="$MISSING $f"
    done
    # apt checks every dependency BEFORE changing anything: a mismatch aborts cleanly (installing the files
    # one by one with dpkg would leave half-configured packages behind)
    if [ -n "$MISSING" ] && ! apt-get install -y -q --no-download --no-install-recommends $MISSING; then
      log "WARNING: the bundled Apache packages do not fit this OS (exported from a different release?)"
    fi
    rm -rf "$D"
  fi"""
        extract = f"""
log "Extracting the export into {root} (this can take a while for large depots)"
{_py(_PY_EXTRACT, {"ZIP": zp, "DEST": root})}
"""
    if c.custom_cert:
        cert = f"""install -m 0644 {sec('server.crt')} {CONF_DIR}/server.crt
install -m 0600 {sec('server.key')} {CONF_DIR}/server.key"""
    else:
        cert = f"""if [ ! -s {CONF_DIR}/server.crt ] || [ "${{REGENERATE_CERT:-0}}" = 1 ]; then
  log "Creating a self-signed certificate for {c.server_name}"
  openssl req -x509 -newkey rsa:3072 -sha256 -days 825 -nodes \\
    -keyout {CONF_DIR}/server.key -out {CONF_DIR}/server.crt \\
    -subj {q('/O=ICTBIT/OU=VCF Offline Depot/CN=' + c.server_name)} \\
    -addext {q(f'subjectAltName=DNS:{c.server_name},IP:{c.ip}')} \\
    -addext 'keyUsage=critical,digitalSignature,keyEncipherment' -addext 'extendedKeyUsage=serverAuth'
  chmod 0600 {CONF_DIR}/server.key
fi"""
    tls_block = cert if c.mode != "http" else "# HTTP mode: no certificate"
    if c.mode == "https-basic":
        auth = f"""if command -v htpasswd >/dev/null; then
  htpasswd -iBc {CONF_DIR}/htpasswd {q(c.username)} < {sec('basic-auth-password')} 2>/dev/null
else
  printf '%s:%s\\n' {q(c.username)} "$(openssl passwd -apr1 -stdin < {sec('basic-auth-password')})" > {CONF_DIR}/htpasswd
fi
chown root:"$WEBGROUP" {CONF_DIR}/htpasswd; chmod 0640 {CONF_DIR}/htpasswd"""
    else:
        auth = f"rm -f {CONF_DIR}/htpasswd"
    expect = "401" if c.mode == "https-basic" else "200"
    return f"""#!/bin/bash
# VCF Download Wizard - offline depot repository with Apache (ICTBIT)
set -euo pipefail
log() {{ echo "[repo] $*"; }}
WEB={q(root)}
ZIP={q(zp)}
command -v python3 >/dev/null || {{ echo "ERROR: python3 is required on this server"; exit 2; }}
if [ -n "$ZIP" ] && [ ! -f "$ZIP" ]; then echo "ERROR: export file $ZIP not found"; exit 2; fi

if command -v apt-get >/dev/null; then
  FAMILY=debian; SVC=apache2; WEBGROUP=www-data
  export DEBIAN_FRONTEND=noninteractive
  if [ -n "$(dpkg --audit 2>/dev/null)" ]; then
    echo "ERROR: the package system has unfinished installs - nothing was changed. Details:"; dpkg --audit
    echo "HINT: fix it first (e.g. 'sudo dpkg --configure -a' or remove the listed packages), then try again."
    exit 22
  fi
  if ! dpkg-query -W -f='${{Status}}' apache2 2>/dev/null | grep -q "ok installed"; then{offline_debs}
    if ! dpkg-query -W -f='${{Status}}' apache2 2>/dev/null | grep -q "ok installed"; then
      log "Installing Apache from the internet / local mirror (apt)"
      if ! {{ apt-get update -q && apt-get install -y -q apache2; }}; then
        echo "ERROR: Apache is not installed and could not be downloaded."
        echo "HINT: export again with 'Include Apache for offline install', or install apache2 from your OS media."
        exit 20
      fi
    fi
  else
    log "Apache is already installed"
  fi
elif command -v dnf >/dev/null || command -v tdnf >/dev/null; then
  FAMILY=rhel; SVC=httpd; WEBGROUP=apache
  PM=$(command -v dnf || command -v tdnf)
  rpm -q httpd mod_ssl >/dev/null 2>&1 || "$PM" install -y httpd mod_ssl || {{
    echo "ERROR: could not install httpd + mod_ssl (no repository reachable?)"; exit 20; }}
else
  echo "ERROR: unsupported OS (needs apt, dnf or tdnf)"; exit 2
fi
getent group "$WEBGROUP" >/dev/null || WEBGROUP=root

# an earlier nginx depot from this wizard would hold the same port
if [ -f /etc/nginx/conf.d/vcf-depot.conf ]; then
  log "Removing the previous nginx depot site (replaced by Apache)"
  rm -f /etc/nginx/conf.d/vcf-depot.conf
  if ls /etc/nginx/conf.d/*.conf /etc/nginx/sites-enabled/* >/dev/null 2>&1; then systemctl restart nginx || true
  else systemctl disable --now nginx >/dev/null 2>&1 || true; fi
fi
if command -v ss >/dev/null && ss -ltnpH "sport = :{port}" 2>/dev/null | grep -v -E 'apache2|httpd' | grep -q .; then
  echo "ERROR: port {port} is used by another program:"; ss -ltnpH "sport = :{port}"; exit 21
fi
# Kubernetes hostPort / DNAT (e.g. MicroK8s ingress) owns a port without any listening socket
if ! ss -ltnH "sport = :{port}" 2>/dev/null | grep -q .; then
  for a in 127.0.0.1 $(hostname -I 2>/dev/null | awk '{{print $1}}'); do
    if timeout 2 bash -c "</dev/tcp/$a/{port}" 2>/dev/null; then
      echo "ERROR: port {port} on this server is already taken (probably a container / Kubernetes ingress)."
      echo "HINT: choose another port under 'Use my own certificate or port', or use a different server."
      exit 21
    fi
  done
fi

mkdir -p "$WEB"
{extract}
log "Setting read permissions for the web server"
p="$WEB"; while [ "$p" != "/" ]; do chmod o+x "$p" 2>/dev/null || true; p=$(dirname "$p"); done
find "$WEB" -type d -exec chmod o+rx {{}} + 2>/dev/null || true
find "$WEB" -type f -exec chmod o+r {{}} + 2>/dev/null || true

mkdir -p {CONF_DIR}; chmod 0755 {CONF_DIR}
{tls_block}
{auth}

log "Configuring Apache"
if [ "$FAMILY" = debian ]; then
  cat > /etc/apache2/sites-available/vcf-depot.conf <<'APACHE_EOF'
{conf_deb}APACHE_EOF
  a2enmod ssl alias >/dev/null
  a2dissite 000-default default-ssl >/dev/null 2>&1 || true
  a2ensite vcf-depot >/dev/null
else
  cat > /etc/httpd/conf.d/vcf-depot.conf <<'APACHE_EOF'
{conf_rhel}APACHE_EOF
  command -v restorecon >/dev/null && restorecon -R "$WEB" {CONF_DIR} 2>/dev/null || true
fi
apachectl configtest
systemctl enable "$SVC" >/dev/null 2>&1 || true
systemctl restart "$SVC"

if command -v ufw >/dev/null && ufw status | grep -q 'Status: active'; then
  log "Opening port {port}/tcp in ufw"; ufw allow {port}/tcp
  [ {port} = 443 ] && ufw allow 80/tcp || true
elif command -v firewall-cmd >/dev/null && firewall-cmd --state >/dev/null 2>&1; then
  firewall-cmd --permanent --add-port={port}/tcp && firewall-cmd --reload
fi

sleep 1
CODE=$(curl -sk -o /dev/null -w '%{{http_code}}' --resolve {q(f'{c.server_name}:{port}:127.0.0.1')} {q(c.url + '/PROD/COMP/')} || true)
log "Check: {c.url}/PROD/COMP/ answered HTTP $CODE (expected {expect})"
log "Done"
echo "DEPOT_URL={c.url}"
if [ {q(c.mode)} != http ] && [ -s {CONF_DIR}/server.crt ]; then
  echo "CERT_SHA256=$(openssl x509 -in {CONF_DIR}/server.crt -noout -fingerprint -sha256 | cut -d= -f2)"
  echo "-----CERT-----"; cat {CONF_DIR}/server.crt; echo "-----END-CERT-----"
fi
exit 0
"""

# ---------------------------------------------------------------------------------------------- standalone .sh
_SETUP_PY_RENDER = r'''
import os, sys
sys.path.insert(0, sys.argv[1])
import vcfw_repo as r
e = os.environ.get
try:
    c = r.RepoConfig(server_name=e("V_NAME", ""), ip=e("V_IP", ""), web_root=e("V_WEB", ""), mode=e("V_MODE", ""),
                     username=e("V_USER") or "vcfdepot", zip_path=e("V_ZIP") or None,
                     port=int(e("V_PORT")) if e("V_PORT") else None, custom_cert=e("V_CERT") == "1")
    sys.stdout.write(r.render_repo_script(c, sys.argv[1]))
except (r.RepoError, ValueError) as x:
    sys.stderr.write("ERROR: %s\n" % x); sys.exit(2)
'''

_SETUP_PY_TOOL = r'''
import os, sys, zipfile, tarfile, shutil
zp, dest = sys.argv[1], sys.argv[2]
pre = "_vcfw/vcf-download-tool/"
with zipfile.ZipFile(zp) as z:
    names = [n for n in z.namelist() if n.startswith(pre) and not n.endswith("/")]
    if not names:
        print("[tool] This export does not include the VCF Download Tool - skipped"); sys.exit(0)
    os.makedirs(dest, exist_ok=True)
    real = os.path.realpath(dest)
    for n in names:
        rel = n[len(pre):]
        if rel.endswith((".tar.gz", ".tgz")) and "/" not in rel:
            tmp = os.path.join(real, ".vcfw-" + rel)
            with z.open(n) as fi, open(tmp, "wb") as fo:
                shutil.copyfileobj(fi, fo, 8 << 20)
            with tarfile.open(tmp) as t:
                for m in t.getmembers():
                    tp = os.path.realpath(os.path.join(real, m.name))
                    if not (tp == real or tp.startswith(real + os.sep)) or m.issym() and os.path.isabs(m.linkname):
                        sys.exit("ERROR: unsafe path in %s: %s" % (rel, m.name))
                t.extractall(real)
            os.remove(tmp)
            continue
        tp = os.path.realpath(os.path.join(real, rel))
        if not tp.startswith(real + os.sep):
            sys.exit("ERROR: unsafe path in zip: " + n)
        os.makedirs(os.path.dirname(tp), exist_ok=True)
        with z.open(n) as fi, open(tp, "wb") as fo:
            shutil.copyfileobj(fi, fo, 8 << 20)
        mode = (z.getinfo(n).external_attr >> 16) & 0o777
        if mode:
            os.chmod(tp, mode)
bins = [os.path.join(r, f) for r, _, fs in os.walk(real) for f in fs if f == "vcf-download-tool" and r.endswith("/bin")]
print("[tool] VCF Download Tool unpacked into %s%s" % (dest, (" - run " + bins[0]) if bins else ""))
'''


def render_setup_sh(defaults: dict | None = None, version: str = "") -> str:
    """A self-contained bash script that sets up the offline depot web server WITHOUT the Wizard: the same
    steps as "Set up an offline repository" (render_repo_script, embedded together with this module).
    Options on the command line; anything missing is asked for when run in a terminal."""
    d = defaults or {}
    # this module travels base64-encoded: its own source contains the heredoc markers used below
    src = base64.encodebytes(open(__file__, "rb").read()).decode()
    dv = lambda k, v="": q(str(d.get(k) or v))   # noqa: E731
    return f"""#!/bin/bash
# VCF Download Wizard {version} (ICTBIT) - set up a VCF offline depot web server (Apache) without the Wizard.
#
#   sudo bash {d.get('script_name') or 'setup-offline-depot.sh'}            asks for what it needs
#   sudo bash setup-offline-depot.sh --zip /data/vcf-depot.zip --server-name depot.lab.local --ip 10.0.0.5 \\
#        --mode https-basic --user vcfdepot --password-file /root/pw.txt --yes
#
# Installs Apache (from the packages bundled in the export when there is no internet), unpacks the export into
# the web folder, creates a certificate and publishes the depot the way VCF expects. Needs python3 and root.
set -euo pipefail
ZIP={dv('zip_path')}
FOLDER_ONLY={'1' if d.get('folder_only') else '0'}
WEB_ROOT={dv('web_root', '/var/www/html')}
SERVER_NAME={dv('server_name')}
IP={dv('ip')}
MODE={dv('mode', 'https-basic')}
USERNAME={dv('username', 'vcfdepot')}
PORT={dv('port')}
CERT=""; KEY=""; PASSWORD_FILE=""; TOOL_DIR=""; YES=0; DRY_RUN=0; REGEN=0

usage() {{ sed -n '2,9p' "$0" | sed 's/^# \\{{0,1\\}}//'; cat <<'USAGE_EOF'
Options:
  --zip FILE            export zip to unpack (default: the only .zip next to this script)
  --folder DIR          serve DIR as it is (already unpacked) instead of a zip
  --web-root DIR        where the depot is served from (default /var/www/html)
  --server-name FQDN    name VCF uses for the depot; goes into the certificate (default: this host's FQDN)
  --ip ADDRESS          IP address of this server (default: the first one)
  --mode MODE           https-basic (user + password, recommended) | https | http
  --user NAME           user name for VCF (https-basic)
  --password-file FILE  file with the password for VCF (else asked for)
  --port N              port (default 443, or 80 for http)
  --cert FILE --key FILE  your own certificate chain and private key (PEM)
  --regenerate-cert     create a new self-signed certificate even if one exists
  --tool-dir DIR        also unpack the VCF Download Tool from the export into DIR
  --dry-run             print the setup steps (bash) and change nothing
  -y, --yes             do not ask; use the defaults and options
USAGE_EOF
}}
case " $* " in *" --dry-run "*|*" -h "*|*" --help "*) ;; *)
  if [ "$(id -u)" != 0 ]; then echo "Root is needed - re-running with sudo"; exec sudo bash "$0" "$@"; fi;; esac
while [ $# -gt 0 ]; do
  case "$1" in
    --zip) ZIP="$2"; FOLDER_ONLY=0; shift 2;;
    --folder) WEB_ROOT="$2"; ZIP=""; FOLDER_ONLY=1; shift 2;;
    --web-root) WEB_ROOT="$2"; shift 2;;
    --server-name) SERVER_NAME="$2"; shift 2;;
    --ip) IP="$2"; shift 2;;
    --mode) MODE="$2"; shift 2;;
    --user) USERNAME="$2"; shift 2;;
    --password-file) PASSWORD_FILE="$2"; shift 2;;
    --port) PORT="$2"; shift 2;;
    --cert) CERT="$2"; shift 2;;
    --key) KEY="$2"; shift 2;;
    --regenerate-cert) REGEN=1; shift;;
    --tool-dir) TOOL_DIR="$2"; shift 2;;
    --dry-run) DRY_RUN=1; shift;;
    -y|--yes) YES=1; shift;;
    -h|--help) usage; exit 0;;
    *) echo "Unknown option: $1"; usage; exit 2;;
  esac
done
command -v python3 >/dev/null || {{ echo "ERROR: python3 is required on this server"; exit 2; }}
HERE=$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)
if [ -z "$ZIP" ] && [ "$FOLDER_ONLY" = 0 ]; then
  shopt -s nullglob; Z=("$HERE"/*.zip); shopt -u nullglob
  [ ${{#Z[@]}} = 1 ] && ZIP="${{Z[0]}}"
fi
[ -n "$SERVER_NAME" ] || SERVER_NAME=$(hostname -f 2>/dev/null || hostname)
[ -n "$IP" ] || IP=$(hostname -I 2>/dev/null | awk '{{print $1}}')
INTERACTIVE=0; [ "$YES" = 0 ] && [ -t 0 ] && INTERACTIVE=1
ask() {{ [ "$INTERACTIVE" = 1 ] || return 0; local a; read -rp "$2 [${{!1}}]: " a || true; [ -z "$a" ] || printf -v "$1" '%s' "$a"; }}
if [ "$INTERACTIVE" = 1 ]; then
  echo "VCF offline depot setup - press Enter to keep the value in [brackets]"
  [ "$FOLDER_ONLY" = 1 ] || ask ZIP "Export zip to unpack (empty: serve the web folder as it is)"
  ask WEB_ROOT "Web folder"
  ask SERVER_NAME "Depot name (FQDN) VCF will use"
  ask IP "IP address of this server"
  ask MODE "Login: https-basic | https | http"
  [ "$MODE" != https-basic ] || ask USERNAME "User name for VCF"
  [ -n "$TOOL_DIR" ] || {{ [ -z "$ZIP" ] || ! python3 -c 'import sys,zipfile; sys.exit(0 if any(n.startswith("_vcfw/vcf-download-tool/") for n in zipfile.ZipFile(sys.argv[1]).namelist()) else 1)' "$ZIP" 2>/dev/null || ask TOOL_DIR "The export includes the VCF Download Tool - unpack it into (empty: skip)"; }}
fi
[ -z "$ZIP" ] || [ -f "$ZIP" ] || {{ echo "ERROR: export file $ZIP not found"; exit 2; }}
case "$ZIP" in ""|/*) ;; *) ZIP="$(pwd)/$ZIP";; esac

SECRETS=$(mktemp -d); chmod 0700 "$SECRETS"; trap 'rm -rf "$SECRETS"' EXIT
V_CERT=0
if [ -n "$CERT$KEY" ]; then
  [ -f "$CERT" ] && [ -f "$KEY" ] || {{ echo "ERROR: --cert and --key must both be existing PEM files"; exit 2; }}
  cp "$CERT" "$SECRETS/server.crt"; cp "$KEY" "$SECRETS/server.key"; V_CERT=1
fi
if [ "$MODE" = https-basic ]; then
  if [ -n "$PASSWORD_FILE" ]; then
    [ -s "$PASSWORD_FILE" ] || {{ echo "ERROR: password file $PASSWORD_FILE is empty or missing"; exit 2; }}
    head -n1 "$PASSWORD_FILE" | tr -d '\\r\\n' > "$SECRETS/basic-auth-password"
  elif [ "$DRY_RUN" = 1 ]; then
    printf 'dry-run' > "$SECRETS/basic-auth-password"
  elif [ -t 0 ]; then
    while :; do
      read -rsp "Password VCF will use for the depot: " P1; echo
      read -rsp "Repeat the password: " P2; echo
      [ -n "$P1" ] && [ "$P1" = "$P2" ] && break; echo "Empty or not the same - try again."
    done
    printf '%s' "$P1" > "$SECRETS/basic-auth-password"; unset P1 P2
  else
    echo "ERROR: https-basic needs a password: use --password-file FILE (or run in a terminal)"; exit 2
  fi
fi

python3 -c 'import base64,sys; open(sys.argv[1],"wb").write(base64.decodebytes(sys.stdin.read().encode()))' "$SECRETS/vcfw_repo.py" <<'VCFW_REPO_B64'
{src.rstrip(chr(10))}
VCFW_REPO_B64
export V_NAME="$SERVER_NAME" V_IP="$IP" V_WEB="$WEB_ROOT" V_MODE="$MODE" V_USER="$USERNAME" V_ZIP="$ZIP" V_PORT="$PORT" V_CERT
python3 - "$SECRETS" > "$SECRETS/repo.sh" <<'VCFW_RENDER'
{_SETUP_PY_RENDER.strip()}
VCFW_RENDER
if [ "$DRY_RUN" = 1 ]; then cat "$SECRETS/repo.sh"; exit 0; fi
[ "$REGEN" = 1 ] && export REGENERATE_CERT=1
echo "Setting up the depot $SERVER_NAME ($IP), web folder $WEB_ROOT${{ZIP:+, from $ZIP}}"
bash "$SECRETS/repo.sh"
if [ -n "$TOOL_DIR" ] && [ -n "$ZIP" ]; then
  python3 - "$ZIP" "$TOOL_DIR" <<'VCFW_TOOL_PY'
{_SETUP_PY_TOOL.strip()}
VCFW_TOOL_PY
fi
"""
