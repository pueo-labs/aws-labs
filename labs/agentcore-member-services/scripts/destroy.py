#!/usr/bin/env python3
"""Destroy & verify: delete run-owned stack and independently confirm inventory is gone."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    ensure_run_id,
    inventory_path,
    read_inventory,
    redact_account_ids,
    require_aws_cli,
)


def _run_aws(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["aws", *args], capture_output=True, text=True, check=False)


def _is_not_found(proc: subprocess.CompletedProcess[str]) -> bool:
    if proc.returncode == 0:
        return False
    combined = (proc.stderr + proc.stdout).lower()
    return any(
        token in combined
        for token in (
            "does not exist",
            "notfound",
            "resourcenotfound",
            "nosuchentity",
            "cannot be found",
            "not found",
        )
    )


def destroy_stack(run_id: str, region: str = "", skip_verify: bool = False, redact: bool = False) -> dict[str, Any]:
    require_aws_cli()
    inv_file = inventory_path(run_id)
    inv = read_inventory(run_id)
    sname = inv["stack_name"]
    eff_region = region or inv["region"]

    print(f"Destroying stack {sname} in {eff_region} for run {run_id}", file=sys.stderr)
    desc = _run_aws(["cloudformation", "describe-stacks", "--stack-name", sname, "--region", eff_region])
    if desc.returncode == 0:
        del_proc = _run_aws(["cloudformation", "delete-stack", "--stack-name", sname, "--region", eff_region])
        if del_proc.returncode != 0:
            raise RuntimeError(f"delete-stack failed: {del_proc.stderr or del_proc.stdout}")
        print("Waiting for stack delete...", file=sys.stderr)
        wait = _run_aws(
            ["cloudformation", "wait", "stack-delete-complete", "--stack-name", sname, "--region", eff_region]
        )
        if wait.returncode != 0:
            events = _run_aws(
                [
                    "cloudformation",
                    "describe-stack-events",
                    "--stack-name",
                    sname,
                    "--region",
                    eff_region,
                    "--query",
                    "StackEvents[?contains(ResourceStatus, 'FAILED')].[LogicalResourceId,ResourceStatusReason]",
                    "--output",
                    "json",
                ]
            )
            raise RuntimeError(f"stack did not reach DELETE_COMPLETE:\n{wait.stderr}\n{events.stdout}")
    else:
        print("Stack already absent (treat as deleted).", file=sys.stderr)

    if skip_verify:
        return {
            "stage": "Destroy & verify",
            "run_id": run_id,
            "stack_name": sname,
            "region": eff_region,
            "skipped_verify": True,
            "clean": None,
        }

    checks: list[dict[str, Any]] = []
    remaining: list[dict[str, str]] = []
    outputs = inv.get("outputs", {})

    def record_absent(rtype: str, rid: str, proc: subprocess.CompletedProcess[str]) -> None:
        absent = proc.returncode != 0
        if not absent:
            remaining.append({"type": rtype, "id": rid})
        elif not _is_not_found(proc):
            # Unknown error is NOT clean per lifecycle contract
            remaining.append({"type": rtype, "id": rid, "error": (proc.stderr or proc.stdout).strip()})
            absent = False
        checks.append({"type": rtype, "resource": rid, "absent": absent})

    # 1. CloudFormation stack
    record_absent(
        "AWS::CloudFormation::Stack",
        sname,
        _run_aws(["cloudformation", "describe-stacks", "--stack-name", sname, "--region", eff_region]),
    )

    # 2. Lambda function
    lambda_name = outputs.get("lambda_name")
    if lambda_name:
        record_absent(
            "AWS::Lambda::Function",
            lambda_name,
            _run_aws(["lambda", "get-function", "--function-name", lambda_name, "--region", eff_region]),
        )

    # 3. Lambda CloudWatch Log Group
    log_group = outputs.get("log_group_name") or (f"/aws/lambda/{lambda_name}" if lambda_name else "")
    if log_group:
        lg_proc = _run_aws(
            [
                "logs",
                "describe-log-groups",
                "--log-group-name-prefix",
                log_group,
                "--region",
                eff_region,
                "--output",
                "json",
            ]
        )
        lg_absent = False
        if lg_proc.returncode == 0:
            groups = json.loads(lg_proc.stdout).get("logGroups", [])
            present = any(g.get("logGroupName") == log_group for g in groups)
            lg_absent = not present
            if present:
                remaining.append({"type": "AWS::Logs::LogGroup", "id": log_group})
        else:
            remaining.append({"type": "AWS::Logs::LogGroup", "id": log_group, "error": lg_proc.stderr.strip()})
        checks.append({"type": "AWS::Logs::LogGroup", "resource": log_group, "absent": lg_absent})

    # 4. IAM roles
    for item in inv.get("stack_resources", []):
        if item.get("Type") == "AWS::IAM::Role" and item.get("PhysicalId"):
            role = item["PhysicalId"]
            record_absent("AWS::IAM::Role", role, _run_aws(["iam", "get-role", "--role-name", role]))

    # 5. AgentCore Harness, Gateway, PolicyEngine
    harness_id = outputs.get("harness_id")
    if harness_id:
        record_absent(
            "AWS::BedrockAgentCore::Harness",
            harness_id,
            _run_aws(
                ["bedrock-agentcore-control", "get-harness", "--harness-id", harness_id, "--region", eff_region]
            ),
        )
    gateway_id = outputs.get("gateway_id")
    if gateway_id:
        record_absent(
            "AWS::BedrockAgentCore::Gateway",
            gateway_id,
            _run_aws(
                [
                    "bedrock-agentcore-control",
                    "get-gateway",
                    "--gateway-identifier",
                    gateway_id,
                    "--region",
                    eff_region,
                ]
            ),
        )
    policy_engine_id = outputs.get("policy_engine_id")
    if policy_engine_id:
        record_absent(
            "AWS::BedrockAgentCore::PolicyEngine",
            policy_engine_id,
            _run_aws(
                [
                    "bedrock-agentcore-control",
                    "get-policy-engine",
                    "--policy-engine-id",
                    policy_engine_id,
                    "--region",
                    eff_region,
                ]
            ),
        )

    receipt: dict[str, Any] = {
        "stage": "Destroy & verify",
        "run_id": inv["run_id"],
        "stack_name": sname,
        "region": eff_region,
        "label": "LIVE destroy receipt (operator-run)",
        "live_verified_by_repo": False,
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
        "remaining": remaining,
        "clean": len(remaining) == 0,
    }

    if len(remaining) == 0:
        inv["destroyed_at"] = receipt["verified_at"]
        inv["destroy_verified_clean"] = True
        inv_file.write_text(json.dumps(inv, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if redact:
        receipt = json.loads(redact_account_ids(json.dumps(receipt)))
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description="Destroy Member Operations AgentCore sandbox")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--region", default="")
    parser.add_argument("--skip-verify", action="store_true")
    parser.add_argument("--redact", action="store_true", help="Scrub 12-digit AWS account IDs")
    parser.add_argument("--out", default="", help="Optional path to write destroy receipt JSON")
    args = parser.parse_args()

    run_id = ensure_run_id(args.run_id)
    receipt = destroy_stack(run_id=run_id, region=args.region, skip_verify=args.skip_verify, redact=args.redact)
    text = json.dumps(receipt, indent=2, sort_keys=True)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    if receipt.get("clean") is False:
        print("ERROR: resources remain after destroy; cleanup is NOT clean.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
