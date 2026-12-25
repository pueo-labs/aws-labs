#!/usr/bin/env python3
"""Render digest-bound evidence status from receipts; flags stale templates automatically (#12)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
LAB_ROOT = SCRIPTS_DIR.parent
REPO_ROOT = LAB_ROOT.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.aws_labs_core.render_claims import evaluate_claim_freshness  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Check digest-bound claim freshness for this lab")
    parser.add_argument("--lab-root", default=str(LAB_ROOT))
    parser.add_argument("--fail-if-stale", action="store_true")
    args = parser.parse_args()

    status = evaluate_claim_freshness(Path(args.lab_root))
    print(json.dumps(status, indent=2, sort_keys=True))
    if args.fail_if_stale and status["effective_tier"] == "stale":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
