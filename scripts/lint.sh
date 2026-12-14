#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

bash -n scripts/*.sh
python3 -m py_compile scripts/*.py tests/*.py
echo "lint OK"
