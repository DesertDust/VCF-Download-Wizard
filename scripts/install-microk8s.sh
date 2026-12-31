#!/usr/bin/env bash
# VCF Download Wizzard - prepare this machine: MicroK8s + addons + image builder. (c) ICTBIT
# Idempotent. Needs sudo. Works on small VMs (2 vCPU / 2 GB): no registry addon, images are
# imported straight into MicroK8s' containerd by deploy.sh.
set -euo pipefail
log() { printf '\033[38;5;105m[install]\033[0m %s\n' "$*"; }
retry() { local n; for n in 1 2 3 4 5; do "$@" && return 0; log "retry $n: $*"; sleep 15; done; return 1; }

if ! command -v microk8s >/dev/null; then
  log "Installing MicroK8s (snap, classic)"
  sudo snap install microk8s --classic
fi
log "Waiting for MicroK8s"
sudo microk8s status --wait-ready >/dev/null
sudo usermod -a -G microk8s "$USER" || true

for addon in dns hostpath-storage ingress; do
  if ! sudo microk8s status --format short 2>/dev/null | grep -q "core/${addon}: enabled"; then
    log "Enabling addon: $addon"
    retry sudo microk8s enable "$addon"
    sudo microk8s status --wait-ready >/dev/null
  fi
done

if ! command -v docker >/dev/null; then
  log "Installing Docker engine (image builder)"
  sudo apt-get update -q && sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q docker.io
fi
sudo systemctl enable --now docker >/dev/null 2>&1 || true
sudo usermod -aG docker "$USER" || true

retry sudo microk8s kubectl get nodes -o wide
log "Done. MicroK8s with dns + ingress and the docker image builder are ready."
