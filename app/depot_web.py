"""Offline depot web server (nginx) for VCF, following Broadcom's
"Set Up an Offline Depot Web Server" guide (9.1), adapted to nginx and to
Ubuntu/Debian, Photon OS and RHEL-family VMs.

Supported auth modes (VCF 9.1+): HTTPS + basic auth, HTTPS without auth,
HTTP without auth.
"""
from __future__ import annotations

import ipaddress
import re
import shlex
from dataclasses import dataclass

MODES = ("https-basic", "https", "http")
_HOST = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")
_PATH = re.compile(r"^/[A-Za-z0-9._/-]*$")
_USER = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_OWNER = re.compile(r"^[A-Za-z0-9._@-]{1,128}$")  # allows AD/SSSD logins like user@domain
CONF_DIR = "/etc/nginx/vcf-depot"


class DepotWebError(ValueError):
    pass


@dataclass
class DepotWebConfig:
    server_name: str
    ip: str
    depot_root: str
    mode: str = "https-basic"
    username: str = "vcfdepot"
    owner: str = ""
    custom_cert: bool = False
    port: int | None = None

    def validate(self) -> None:
        if not _HOST.match(self.server_name or ""):
            raise DepotWebError("server name must be a valid FQDN, hostname or IP")
        try:
            ipaddress.ip_address(self.ip)
        except ValueError as exc:
            raise DepotWebError("IP address is invalid") from exc
        if not _PATH.match(self.depot_root or "") or self.depot_root in ("/", "/etc", "/usr", "/root"):
            raise DepotWebError("depot root must be an absolute path (letters, digits, . _ - /)")
        if self.mode not in MODES:
            raise DepotWebError(f"mode must be one of {', '.join(MODES)}")
        if self.mode == "https-basic" and not _USER.match(self.username or ""):
            raise DepotWebError("basic auth username may contain letters, digits, . _ -")
        if self.owner and not _OWNER.match(self.owner):
            raise DepotWebError("invalid owner user name")
        if self.port is not None and not (1 <= int(self.port) <= 65535):
            raise DepotWebError("invalid port")

    @property
    def effective_port(self) -> int:
        return int(self.port or (80 if self.mode == "http" else 443))

    @property
    def url(self) -> str:
        scheme = "http" if self.mode == "http" else "https"
        default = 80 if scheme == "http" else 443
        port = "" if self.effective_port == default else f":{self.effective_port}"
        return f"{scheme}://{self.server_name}{port}"


def render_nginx_conf(c: DepotWebConfig) -> str:
    c.validate()
    root = c.depot_root.rstrip("/") or "/"
    tls = c.mode != "http"
    auth = c.mode == "https-basic"
    lines = [
        "# VCF offline depot - managed by VCF Download Wizzard (ICTBIT). Manual edits will be overwritten.",
    ]
    if auth:
        lines += [
            "map $http_cookie $vcf_depot_vxrail_auth {",
            '    "~ngssosession=ngsso-token" off;   # VxRail VVS cookie validation (VCF 5.0)',
            '    default "VCF Offline Depot";',
            "}",
        ]
    lines += ["server {"]
    if tls:
        lines += [f"    listen {c.effective_port} ssl;", f"    listen [::]:{c.effective_port} ssl;",
                  f"    ssl_certificate {CONF_DIR}/server.crt;", f"    ssl_certificate_key {CONF_DIR}/server.key;",
                  "    ssl_protocols TLSv1.2 TLSv1.3;", "    ssl_prefer_server_ciphers on;"]
    else:
        lines += [f"    listen {c.effective_port};", f"    listen [::]:{c.effective_port};"]
    lines += [
        f"    server_name {c.server_name} {c.ip};",
        f"    root {root};",
        "    autoindex on;",
        "    client_max_body_size 0;",
        "    sendfile on;",
        "    tcp_nopush on;",
        "    access_log /var/log/nginx/vcf-depot.access.log;",
        "    error_log /var/log/nginx/vcf-depot.error.log;",
    ]
    if auth:
        basic = [f'        auth_basic "VCF Offline Depot";', f"        auth_basic_user_file {CONF_DIR}/htpasswd;"]
        lines += ["    location /PROD/COMP/ {", *basic, "    }",
                  "    location = /PROD/COMP/Compatibility/VxrailCompatibilityData.json {",
                  "        auth_basic $vcf_depot_vxrail_auth;", f"        auth_basic_user_file {CONF_DIR}/htpasswd;",
                  "    }",
                  "    location /PROD/metadata/ {", *basic, "    }",
                  "    location /PROD/vsan/hcl/ {", "        auth_basic off;", "    }",
                  "    location /umds-patch-store/ {", "        auth_basic off;", "    }"]
    lines += [
        "    # Needed only for VCF 5.1.0.0",
        f"    location = /products/v1/bundles/lastupdatedtime {{ alias {root}/PROD/vsan/hcl/lastupdatedtime.json; }}",
        f"    location = /products/v1/bundles/all {{ alias {root}/PROD/vsan/hcl/all.json; }}",
        "}",
    ]
    return "\n".join(lines) + "\n"


def render_setup_script(c: DepotWebConfig, secret_dir: str) -> str:
    """Bash script run with sudo on the VM. Secrets are read from files in secret_dir."""
    c.validate()
    q = shlex.quote
    conf = render_nginx_conf(c)
    root = c.depot_root.rstrip("/")
    sd = secret_dir.rstrip("/")
    if c.custom_cert:
        cert_block = f"""install -m 0644 {q(sd + '/server.crt')} {CONF_DIR}/server.crt
install -m 0600 {q(sd + '/server.key')} {CONF_DIR}/server.key"""
    else:
        cert_block = f"""if [ ! -s {CONF_DIR}/server.crt ] || [ "${{REGENERATE_CERT:-0}}" = 1 ]; then
  openssl req -x509 -newkey rsa:3072 -sha256 -days 825 -nodes \\
    -keyout {CONF_DIR}/server.key -out {CONF_DIR}/server.crt \\
    -subj {q('/C=IL/O=ICTBIT/OU=VCF Offline Depot/CN=' + c.server_name)} \\
    -addext {q(f'subjectAltName=DNS:{c.server_name},IP:{c.ip}')} \\
    -addext 'keyUsage=critical,digitalSignature,keyEncipherment' -addext 'extendedKeyUsage=serverAuth'
  chmod 0600 {CONF_DIR}/server.key
fi"""
    tls_block = cert_block if c.mode != "http" else "# HTTP mode: no certificate"
    if c.mode == "https-basic":
        auth_block = f"""HASH=$(openssl passwd -6 -stdin < {q(sd + '/basic-auth-password')})
printf '%s:%s\\n' {q(c.username)} "$HASH" > {CONF_DIR}/htpasswd
chown root:"$WEBGROUP" {CONF_DIR}/htpasswd; chmod 0640 {CONF_DIR}/htpasswd"""
    else:
        auth_block = f"rm -f {CONF_DIR}/htpasswd"
    owner = q(c.owner) if c.owner else '"${SUDO_USER:-root}"'
    return f"""#!/bin/bash
# VCF Download Wizzard - offline depot web server setup (ICTBIT)
set -euo pipefail
log() {{ echo "[depot-setup] $*"; }}
if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  log "Installing nginx + openssl (apt)"
  apt-get update -y -q && apt-get install -y -q nginx openssl
  WEBGROUP=www-data
elif command -v tdnf >/dev/null; then
  log "Installing nginx + openssl (tdnf)"; tdnf install -y nginx openssl; WEBGROUP=nginx
elif command -v dnf >/dev/null; then
  log "Installing nginx + openssl (dnf)"; dnf install -y nginx openssl; WEBGROUP=nginx
else
  echo "Unsupported distribution: no apt-get/tdnf/dnf" >&2; exit 2
fi
getent group "$WEBGROUP" >/dev/null || WEBGROUP=root

log "Preparing depot root {root}"
mkdir -p {q(root)}
chown {owner}:"$WEBGROUP" {q(root)} || true
chmod 2775 {q(root)}
# nginx must be able to traverse every parent directory
p={q(root)}; while [ "$p" != "/" ]; do chmod o+x "$p" 2>/dev/null || true; p=$(dirname "$p"); done
find {q(root)} -type d -exec chmod o+rx {{}} + 2>/dev/null || true
find {q(root)} -type f -exec chmod o+r {{}} + 2>/dev/null || true

mkdir -p {CONF_DIR}; chmod 0755 {CONF_DIR}
{tls_block}
{auth_block}

log "Writing nginx site"
mkdir -p /etc/nginx/conf.d
cat > /etc/nginx/conf.d/vcf-depot.conf <<'NGINX_EOF'
{conf}NGINX_EOF
if [ -e /etc/nginx/sites-enabled/default ] && grep -q 'listen 80 default_server' /etc/nginx/sites-enabled/default \\
   && [ {c.effective_port} = 80 ]; then rm -f /etc/nginx/sites-enabled/default; fi
nginx -t
systemctl enable nginx >/dev/null 2>&1 || true
systemctl restart nginx

if command -v ufw >/dev/null && ufw status | grep -q 'Status: active'; then
  log "Opening port {c.effective_port}/tcp in ufw"; ufw allow {c.effective_port}/tcp
elif command -v firewall-cmd >/dev/null && firewall-cmd --state >/dev/null 2>&1; then
  firewall-cmd --permanent --add-port={c.effective_port}/tcp && firewall-cmd --reload
fi

log "Done"
echo "DEPOT_URL={c.url}"
[ -s {CONF_DIR}/server.crt ] && [ {q(c.mode)} != http ] && {{
  echo "CERT_SHA256=$(openssl x509 -in {CONF_DIR}/server.crt -noout -fingerprint -sha256 | cut -d= -f2)"
  echo "-----CERT-----"; cat {CONF_DIR}/server.crt
}}
exit 0
"""
