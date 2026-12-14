#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

mkdir -p .runtime/aws-emulator
chmod 700 .runtime/aws-emulator

docker compose -f manifests/compose/docker-compose.yml up -d --build
bash scripts/wait-for-health.sh

if [[ ! -x .venv/bin/python ]]; then
  echo "Missing .venv. Run 'make venv' first." >&2
  exit 1
fi

.venv/bin/python scripts/bootstrap.py
