#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
port="${AWS_EMULATOR_PORT:-9297}"
ca="$root/.runtime/aws-emulator/$port/ca.pem"
url="${AWS_ENDPOINT_URL:-https://127.0.0.1:$port}/__admin/health"

for _ in $(seq 1 60); do
  if [[ -f "$ca" ]] && curl -fsS --cacert "$ca" "$url" >/dev/null 2>&1; then
    echo "aws-emulator healthy at $url"
    exit 0
  fi
  sleep 1
done

echo "aws-emulator did not become healthy at $url" >&2
exit 1
