#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

mkdir -p .runtime/aws-emulator
chmod 700 .runtime/aws-emulator

docker compose -f manifests/compose/docker-compose.yml up -d --build
bash scripts/wait-for-health.sh

if [[ ! -x .venv/bin/python ]]; then
  echo "Missing .venv. Run 'make venv' first." >&2
  exit 1
fi

.venv/bin/python scripts/bootstrap.py
.venv/bin/python scripts/bootstrap_etl.py

console_port="${STACKPORT_UI_PORT:-8088}"
console_url="http://127.0.0.1:${console_port}"
console_ready=0
for _ in $(seq 1 60); do
  if curl -fsS "${console_url}/api/health" >/dev/null 2>&1; then
    console_ready=1
    break
  fi
  sleep 1
done

if [[ "$console_ready" -ne 1 ]]; then
  echo "StackPort console did not become healthy at ${console_url}" >&2
  docker compose -f manifests/compose/docker-compose.yml logs --tail=50 stackport >&2 || true
  exit 1
fi

echo "stackport console ready at ${console_url}"
