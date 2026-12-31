#!/usr/bin/env bash
# Run the test-suite. (c) ICTBIT
set -euo pipefail
cd "$(dirname "$0")/.."
VCFW_NO_AUTOAPP=1 .venv/bin/pytest -q tests/ "$@"
node --check app/static/js/app.js
