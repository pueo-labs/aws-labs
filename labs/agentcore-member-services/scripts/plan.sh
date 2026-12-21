#!/usr/bin/env bash
# Plan stage wrapper (no AWS apply).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec python3 "${ROOT}/scripts/plan.py" "$@"
