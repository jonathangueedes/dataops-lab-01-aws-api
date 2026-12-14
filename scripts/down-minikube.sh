#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

if [[ -f .runtime/aws-emulator/port-forward.pid ]]; then
  kill "$(cat .runtime/aws-emulator/port-forward.pid)" 2>/dev/null || true
  rm -f .runtime/aws-emulator/port-forward.pid
fi

kubectl delete namespace dataops-lab-01 --ignore-not-found=true
rm -rf .runtime/aws-emulator
