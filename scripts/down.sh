#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

docker compose -f manifests/compose/docker-compose.yml down -v --remove-orphans
rm -rf .runtime/aws-emulator
