#!/usr/bin/env bash
# Destroy & verify wrapper: delegates to cross-platform destroy.py.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY=""
if command -v python3 >/dev/null 2>&1; then
  PY="python3"
elif command -v python >/dev/null 2>&1; then
  PY="python"
else
  echo "ERROR: python3 or python not found" >&2
  exit 2
fi

exec "${PY}" "${ROOT}/scripts/destroy.py" "$@"
