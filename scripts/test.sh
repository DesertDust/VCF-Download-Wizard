#!/usr/bin/env bash
# Run the test-suite. (c) ICTBIT
#   ./scripts/test.sh            full: lint + syntax + all tests in parallel   (~3s)
#   ./scripts/test.sh quick      lint + syntax + stop at first failure, failed tests first
#   ./scripts/test.sh lf         re-run only the tests that failed last time
#   ./scripts/test.sh -k depot   anything else is passed straight to pytest
set -euo pipefail
cd "$(dirname "$0")/.."
export VCFW_NO_AUTOAPP=1
PY=.venv/bin

static() {
  "$PY/ruff" check --select E9,F app tests
  node --check app/static/js/app.js
  for s in scripts/*.sh; do bash -n "$s"; done
}

case "${1:-full}" in
  full)  static; "$PY/pytest" -q -n auto tests/ ;;
  quick) static; "$PY/pytest" -q -x --ff tests/ ;;
  lf)    "$PY/pytest" -q --lf tests/ ;;
  *)     "$PY/pytest" -q "$@" tests/ ;;
esac
