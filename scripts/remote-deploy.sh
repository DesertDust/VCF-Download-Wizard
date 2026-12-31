#!/usr/bin/env bash
# VCF Download Wizard - deploy to a remote Ubuntu VM over SSH (MicroK8s on the VM). (c) ICTBIT
#   ./scripts/remote-deploy.sh ubuntu@10.60.7.247
# Needs key-based SSH and passwordless sudo for that user on the VM.
set -euo pipefail
cd "$(dirname "$0")/.."
TARGET=${1:?usage: remote-deploy.sh user@host}
IP=${TARGET#*@}
DIR=VCF-Download-Wizard
OLD_DIR=VCF-Download-Wizzard             # pre-1.2 checkout: reuse its TLS certificate, then remove it
SSH="ssh -o BatchMode=yes -o ConnectTimeout=10"
log() { printf '\033[38;5;105m[remote]\033[0m %s\n' "$*"; }

$SSH "$TARGET" 'sudo -n true' || { echo "passwordless sudo is required on $TARGET" >&2; exit 1; }
log "Shipping $(git rev-parse --short HEAD) to $TARGET:~/$DIR"
git archive --format=tar --prefix="$DIR/" HEAD | $SSH "$TARGET" "rm -rf ~/$DIR.new && mkdir -p ~/$DIR.new && tar -x -C ~/$DIR.new --strip-components=1 \
  && mkdir -p ~/$DIR && { cp -a ~/$DIR/deploy/tls ~/$DIR.new/deploy/ 2>/dev/null || cp -a ~/$OLD_DIR/deploy/tls ~/$DIR.new/deploy/ 2>/dev/null; }; \
  rm -rf ~/$DIR && mv ~/$DIR.new ~/$DIR && rm -rf ~/$OLD_DIR"
$SSH "$TARGET" "cd ~/$DIR && ./scripts/install-microk8s.sh"
$SSH "$TARGET" "cd ~/$DIR && TAG=$(sed -n 's/^__version__ = \"\(.*\)\"/\1/p' app/__init__.py)-$(git rev-parse --short HEAD) NODE_IP=$IP ./scripts/deploy.sh"
log "Checking from here: https://$IP/api/health"
curl -fsSk "https://$IP/api/health" && echo
log "Open https://$IP"
