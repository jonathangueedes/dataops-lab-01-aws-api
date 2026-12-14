#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

bash scripts/wait-for-health.sh

if [[ ! -x .venv/bin/pytest ]]; then
  echo "Missing .venv. Run 'make venv' first." >&2
  exit 1
fi

.venv/bin/pytest -q tests
