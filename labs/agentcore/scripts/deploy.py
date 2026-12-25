#!/usr/bin/env python3
"""Deploy stage for AgentCore Equipment Checkout Desk (sandbox-guarded, early inventory write)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = LAB_ROOT.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.aws_labs_core.lifecycle import (  # noqa: E402
    deploy_cfn_stack,
    ensure_run_id,
    normalize_caller_principal_arn,
    validate_allowed_account_id,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy AgentCore Equipment Checkout Desk")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--sandbox-confirm", required=True)
    parser.add_argument("--allowed-account-id", default=os.environ.get("AWS_LABS_ALLOWED_ACCOUNT_ID", ""))
    parser.add_argument("--caller-principal-arn", required=True)
    parser.add_argument("--region", default="us-west-2")
    args = parser.parse_args()

    if args.sandbox_confirm != "yes-sandbox":
        print("ERROR: pass --sandbox-confirm yes-sandbox.", file=sys.stderr)
        return 2
    try:
        acct = validate_allowed_account_id(args.allowed_account_id)
        principal = normalize_caller_principal_arn(args.caller_principal_arn)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    inv_path, inv = deploy_cfn_stack(
        LAB_ROOT,
        run_id=ensure_run_id(args.run_id),
        stack_prefix="eqdesk",
        region=args.region,
        allowed_account_id=acct,
        extra_params=[f"ParameterKey=CallerPrincipalArn,ParameterValue={principal}"],
        lambda_output_keys=("LambdaName",),
    )
    print(json.dumps({"deployed": True, "inventory": str(inv_path), "stack_name": inv["stack_name"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
