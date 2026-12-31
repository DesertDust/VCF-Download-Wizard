"""Air-gapped VCF offline depot: export a depot folder as a zip, import it on another server and publish it
with Apache (VCF 9.1 "Set Up an Offline Depot Web Server" layout).

- Export runs as the SSH user and needs only python3 (no zip/unzip packages). It can bundle Apache's
  .deb packages (apt-get download) so the air-gapped server can install Apache without internet.
- Import/publish runs with sudo: installs Apache (from the bundled .debs, else apt/dnf), extracts the zip
  into the web root (zip-slip safe, progress), configures HTTPS + basic auth on PROD/COMP and PROD/metadata.
Everything streams progress lines ("Progress: 42% ...") so the wizard can show a progress bar.
"""
from __future__ import annotations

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
print(f"Exporting {len(files)} files ({human(total)}) from {src}", flush=True)
osr = {}
try:
    for line in open("/etc/os-release"):
        if "=" in line:
            k, v = line.rstrip().split("=", 1); osr[k] = v.strip('"')
except OSError:
    pass
manifest = {"tool": "VCF Download Wizzard (ICTBIT)", "source": src, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "files": len(files), "bytes": total, "os_id": osr.get("ID"), "os_version": osr.get("VERSION_ID"),
            "apache_debs": [os.path.basename(p) for p in extra]}
prog = Progress(total, len(files) + len(extra))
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
    z.writestr("_vcfw/export.json", json.dumps(manifest, indent=2))
os.replace(tmp, out)
prog.add(force=True)
print(f"EXPORT_ZIP={out}")
print(f"EXPORT_BYTES={os.path.getsize(out)}")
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
def render_export_script(source: str, out_zip: str, include_apache: bool = False) -> str:
    src = check_path(source, "folder to export")
    out = check_path(out_zip, "zip file")
    if not out.lower().endswith(".zip"):
        raise RepoError("the export file must end with .zip")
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
# VCF Download Wizzard - export a depot folder as a zip (ICTBIT)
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
FREE=$(df -Pk "$OUT_DIR_REAL" | awk 'NR==2{{print $4}}')
if [ "$FREE" -lt "$NEED" ]; then
  echo "ERROR: not enough free space in $OUT_DIR_REAL: need $((NEED/1024)) MB, free $((FREE/1024)) MB"; exit 4
fi
{debs_block}
{_py(_PY_EXPORT, {"SRC": src, "OUT": out, "DEBS": "$DEBS"})}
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
    L = ["# VCF offline depot - managed by VCF Download Wizzard (ICTBIT). Manual edits will be overwritten."]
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
# VCF Download Wizzard - offline depot repository with Apache (ICTBIT)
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

# an earlier nginx depot from this wizzard would hold the same port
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