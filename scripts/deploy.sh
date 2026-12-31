#!/usr/bin/env bash
# VCF Download Wizzard - build, push and deploy to MicroK8s. (c) ICTBIT
set -euo pipefail
cd "$(dirname "$0")/.."
log() { printf '\033[38;5;117m[deploy]\033[0m %s\n' "$*"; }

NS=vcf-download-wizzard
HOST=${HOST:-vcf-wizzard.local}
REG=localhost:32000
IMG=$REG/vcf-download-wizzard
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' app/__init__.py)
TAG=${TAG:-$VERSION-$(git rev-parse --short HEAD 2>/dev/null || date +%s)}
K="sudo microk8s kubectl"
DOCKER="docker"; docker info >/dev/null 2>&1 || DOCKER="sudo docker"
NODE_IP=${NODE_IP:-$(hostname -I | awk '{print $1}')}

log "Building $IMG:$TAG"
$DOCKER build -t "$IMG:$TAG" -t "$IMG:latest" .
$DOCKER push "$IMG:$TAG"
$DOCKER push "$IMG:latest"

mkdir -p deploy/tls
if [ ! -s deploy/tls/tls.crt ] || [ "${REGENERATE_CERT:-0}" = 1 ]; then
  log "Generating self-signed TLS certificate for $HOST ($NODE_IP)"
  openssl req -x509 -newkey rsa:3072 -sha256 -days 825 -nodes \
    -keyout deploy/tls/tls.key -out deploy/tls/tls.crt \
    -subj "/C=IL/O=ICTBIT/OU=VCF Download Wizzard/CN=$HOST" \
    -addext "subjectAltName=DNS:$HOST,IP:$NODE_IP" \
    -addext "keyUsage=critical,digitalSignature,keyEncipherment" -addext "extendedKeyUsage=serverAuth" 2>/dev/null
  chmod 600 deploy/tls/tls.key
fi

log "Applying manifests"
$K apply -f deploy/k8s/namespace.yaml
$K -n "$NS" create secret tls vcf-download-wizzard-tls --cert=deploy/tls/tls.crt --key=deploy/tls/tls.key \
   --dry-run=client -o yaml | $K apply -f -
$K kustomize deploy/k8s | sed "s#$IMG:latest#$IMG:$TAG#g; s#vcf-wizzard.local#$HOST#g" | $K apply -f -
$K -n "$NS" rollout status deploy/vcf-download-wizzard --timeout=240s

if ! grep -qE "[[:space:]]$HOST([[:space:]]|$)" /etc/hosts; then
  log "Adding $HOST -> $NODE_IP to /etc/hosts"
  echo "$NODE_IP $HOST" | sudo tee -a /etc/hosts >/dev/null
fi

log "Smoke test"
curl -fsSk --resolve "$HOST:443:$NODE_IP" "https://$HOST/api/health" && echo
log "VCF Download Wizzard is live: https://$HOST  (also https://$NODE_IP with Host header / add DNS)"
log "Certificate SHA-256: $(openssl x509 -in deploy/tls/tls.crt -noout -fingerprint -sha256 | cut -d= -f2)"
