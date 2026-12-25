#!/usr/bin/env python3
"""Destroy & verify stage for AgentCore Equipment Checkout Desk."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = LAB_ROOT.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.aws_labs_core.lifecycle import destroy_cfn_stack, ensure_run_id  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Destroy AgentCore Equipment Checkout Desk stack")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--region", default="us-west-2")
    parser.add_argument("--redact", action="store_true")
    args = parser.parse_args()
    receipt = destroy_cfn_stack(
        LAB_ROOT,
        run_id=ensure_run_id(args.run_id),
        stack_prefix="eqdesk",
        region=args.region,
        redact=args.redact,
    )
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0 if receipt["clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
