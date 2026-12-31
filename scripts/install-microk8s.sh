#!/usr/bin/env bash
# VCF Download Wizzard - prepare this machine: MicroK8s + addons + image builder. (c) ICTBIT
# Idempotent. Needs sudo.
set -euo pipefail
log() { printf '\033[38;5;105m[install]\033[0m %s\n' "$*"; }

if ! command -v microk8s >/dev/null; then
  log "Installing MicroK8s (snap, classic)"
  sudo snap install microk8s --classic
fi
log "Waiting for MicroK8s"
sudo microk8s status --wait-ready >/dev/null
sudo usermod -a -G microk8s "$USER" || true
mkdir -p "$HOME/.kube"

for addon in dns hostpath-storage registry ingress; do
  if ! sudo microk8s status --format short 2>/dev/null | grep -q "core/${addon}: enabled"; then
    log "Enabling addon: $addon"
    sudo microk8s enable "$addon"
  fi
done

if ! command -v docker >/dev/null; then
  log "Installing Docker engine (image builder)"
  sudo apt-get update -q && sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q docker.io
fi
sudo systemctl enable --now docker >/dev/null 2>&1 || true
sudo usermod -aG docker "$USER" || true

log "Waiting for the local registry (localhost:32000)"
for i in $(seq 1 60); do curl -fsS http://localhost:32000/v2/ >/dev/null 2>&1 && break; sleep 3; done
sudo microk8s kubectl get nodes -o wide
log "Done. MicroK8s with dns, hostpath-storage, registry, ingress is ready."
