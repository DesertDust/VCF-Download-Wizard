#!/usr/bin/env bash
# VCF Download Wizard - build, push and deploy to MicroK8s. (c) ICTBIT
set -euo pipefail
cd "$(dirname "$0")/.."
log() { printf '\033[38;5;117m[deploy]\033[0m %s\n' "$*"; }

NS=vcf-download-wizard
OLD_NS=vcf-download-wizzard             # pre-1.2 (misspelled) install: migrated once, then removed
HOST=${HOST:-vcf-wizard.local}
REG=localhost:32000
IMG=$REG/vcf-download-wizard
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' app/__init__.py)
TAG=${TAG:-$VERSION-$(git rev-parse --short HEAD 2>/dev/null || date +%s)}
K="sudo microk8s kubectl"
DOCKER="docker"; docker info >/dev/null 2>&1 || DOCKER="sudo docker"
NODE_IP=${NODE_IP:-$(hostname -I | awk '{print $1}')}

log "Building $IMG:$TAG"
$DOCKER build -t "$IMG:$TAG" .
log "Importing image into MicroK8s containerd (no registry needed)"
$DOCKER save "$IMG:$TAG" | sudo microk8s ctr image import -

mkdir -p deploy/tls
if [ -s deploy/tls/tls.crt ] && ! openssl x509 -in deploy/tls/tls.crt -noout -ext subjectAltName 2>/dev/null \
     | grep -q "DNS:$HOST\b"; then
  log "Certificate does not cover $HOST - generating a new one"; REGENERATE_CERT=1
fi
if [ ! -s deploy/tls/tls.crt ] || [ "${REGENERATE_CERT:-0}" = 1 ]; then
  log "Generating self-signed TLS certificate for $HOST ($NODE_IP)"
  openssl req -x509 -newkey rsa:3072 -sha256 -days 825 -nodes \
    -keyout deploy/tls/tls.key -out deploy/tls/tls.crt \
    -subj "/C=IL/O=ICTBIT/OU=VCF Download Wizard/CN=$HOST" \
    -addext "subjectAltName=DNS:$HOST,IP:$NODE_IP" \
    -addext "keyUsage=critical,digitalSignature,keyEncipherment" -addext "extendedKeyUsage=serverAuth" 2>/dev/null
  chmod 600 deploy/tls/tls.key
fi

log "Applying manifests"
$K apply -f deploy/k8s/namespace.yaml
MIGRATE=0
if $K get namespace "$OLD_NS" >/dev/null 2>&1; then
  MIGRATE=1
  if ! $K -n "$NS" get secret vcf-download-wizard-key >/dev/null 2>&1 \
     && OLDKEY=$($K -n "$OLD_NS" get secret vcf-download-wizzard-key -o jsonpath='{.data.VCFW_SECRET_KEY}' 2>/dev/null) \
     && [ -n "$OLDKEY" ]; then
    log "Migrating the encryption key from $OLD_NS (saved activation codes stay readable)"
    $K -n "$NS" create secret generic vcf-download-wizard-key --from-literal=VCFW_SECRET_KEY="$(echo "$OLDKEY" | base64 -d)"
  fi
fi
if ! $K -n "$NS" get secret vcf-download-wizard-key >/dev/null 2>&1; then
  log "Creating the encryption key for saved activation codes (Kubernetes Secret, generated once)"
  $K -n "$NS" create secret generic vcf-download-wizard-key \
     --from-literal=VCFW_SECRET_KEY="$(head -c 32 /dev/urandom | base64 | tr '+/' '-_')"
fi
$K -n "$NS" create secret tls vcf-download-wizard-tls --cert=deploy/tls/tls.crt --key=deploy/tls/tls.key \
   --dry-run=client -o yaml | $K apply -f -
$K kustomize deploy/k8s | sed "s#$IMG:latest#$IMG:$TAG#g; s#vcf-wizard.local#$HOST#g" | $K apply -f -
$K -n "$NS" rollout status deploy/vcf-download-wizard --timeout=240s

if [ "$MIGRATE" = 1 ]; then
  if $K -n "$OLD_NS" get deploy vcf-download-wizzard >/dev/null 2>&1 \
     && [ -z "$($K -n "$NS" exec deploy/vcf-download-wizard -- sh -c 'ls -A /data' 2>/dev/null)" ]; then
    log "Migrating saved servers and settings from $OLD_NS"
    # copy the entries, not "." - /data itself belongs to root and its mode/mtime cannot be set by the app user
    $K -n "$OLD_NS" exec deploy/vcf-download-wizzard -- sh -c 'cd /data && tar -cf - $(ls -A)' \
      | $K -n "$NS" exec -i deploy/vcf-download-wizard -- tar -C /data --no-same-owner -xf -
    $K -n "$NS" rollout restart deploy/vcf-download-wizard
    $K -n "$NS" rollout status deploy/vcf-download-wizard --timeout=240s
  fi
  SUMS='cd /data && find . -type f -exec sha256sum {} + | sort -k2'
  if $K -n "$OLD_NS" get deploy vcf-download-wizzard >/dev/null 2>&1 \
     && [ "$($K -n "$OLD_NS" exec deploy/vcf-download-wizzard -- sh -c "$SUMS")" != "$($K -n "$NS" exec deploy/vcf-download-wizard -- sh -c "$SUMS")" ]; then
    log "WARNING: data in $NS differs from $OLD_NS - keeping $OLD_NS; compare and delete it by hand"
    MIGRATE=0
  fi
fi
if [ "$MIGRATE" = 1 ]; then
  log "Removing the old namespace $OLD_NS"
  $K delete namespace "$OLD_NS" --wait=false
  $K -n ingress delete secret vcf-download-wizzard-tls --ignore-not-found
fi

# Requests to https://<ip>/ carry no SNI: serve our certificate as the controller default instead of the
# ingress "fake certificate". MicroK8s >= 1.35 ships Traefik (TLSStore), older releases ingress-nginx (flag).
if $K get crd tlsstores.traefik.io >/dev/null 2>&1; then
  log "Traefik: setting default TLS certificate"
  $K -n ingress create secret tls vcf-download-wizard-tls --cert=deploy/tls/tls.crt --key=deploy/tls/tls.key \
     --dry-run=client -o yaml | $K apply -f -
  printf 'apiVersion: traefik.io/v1alpha1\nkind: TLSStore\nmetadata:\n  name: default\n  namespace: ingress\nspec:\n  defaultCertificate:\n    secretName: vcf-download-wizard-tls\n' | $K apply -f -
  # Never serve the login form over plain HTTP: redirect web -> websecure.
  printf 'apiVersion: traefik.io/v1alpha1\nkind: Middleware\nmetadata:\n  name: redirect-https\n  namespace: %s\nspec:\n  redirectScheme:\n    scheme: https\n    permanent: true\n' "$NS" | $K apply -f -
  $K -n "$NS" annotate ingress vcf-download-wizard --overwrite \
     "traefik.ingress.kubernetes.io/router.middlewares=$NS-redirect-https@kubernetescrd"
  # Large tool-archive uploads: lift Traefik's 60s entrypoint read timeout (once).
  if ! sudo microk8s helm3 get values traefik -n ingress 2>/dev/null | grep -q "readTimeout"; then
    log "Traefik: disabling the 60s request read timeout for uploads"
    sudo microk8s helm3 upgrade traefik traefik/traefik -n ingress --reuse-values \
      --version "$(sudo microk8s helm3 list -n ingress -o json | sed -n 's/.*"chart":"traefik-\([^"]*\)".*/\1/p')" \
      --set-string ports.websecure.transport.respondingTimeouts.readTimeout=0s \
      --set-string ports.websecure.transport.respondingTimeouts.idleTimeout=1800s \
      --set updateStrategy.rollingUpdate.maxSurge=0 --set updateStrategy.rollingUpdate.maxUnavailable=1
    # hostPort 80/443 DaemonSet: a surge pod can never schedule next to the old one, so replace in place
    $K -n ingress delete pod --field-selector=status.phase=Running -l app.kubernetes.io/name=traefik --wait=false || true
    $K -n ingress rollout status ds/traefik --timeout=180s
  fi
else
  CTRL=$($K -n ingress get ds -o name | head -1)
  if [ -n "$CTRL" ] && ! $K -n ingress get "$CTRL" -o jsonpath='{.spec.template.spec.containers[0].args}' \
       | grep -q "default-ssl-certificate=$NS/vcf-download-wizard-tls"; then
    log "ingress-nginx: setting default TLS certificate"
    $K -n ingress patch "$CTRL" --type=json -p "[{\"op\":\"add\",\"path\":\"/spec/template/spec/containers/0/args/-\",\"value\":\"--default-ssl-certificate=$NS/vcf-download-wizard-tls\"}]"
    $K -n ingress rollout status "$CTRL" --timeout=180s
  fi
fi

if ! grep -qE "[[:space:]]$HOST([[:space:]]|$)" /etc/hosts; then
  log "Adding $HOST -> $NODE_IP to /etc/hosts"
  echo "$NODE_IP $HOST" | sudo tee -a /etc/hosts >/dev/null
fi

log "Smoke test"
for i in $(seq 1 30); do curl -fsSk "https://$NODE_IP/api/health" >/dev/null 2>&1 && break; sleep 2; done
curl -fsSk "https://$NODE_IP/api/health" && echo
curl -fsSk --resolve "$HOST:443:$NODE_IP" "https://$HOST/api/health" && echo
log "VCF Download Wizard is live: https://$NODE_IP  and  https://$HOST"
log "Certificate SHA-256: $(openssl x509 -in deploy/tls/tls.crt -noout -fingerprint -sha256 | cut -d= -f2)"
