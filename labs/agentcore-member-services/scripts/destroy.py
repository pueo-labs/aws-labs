#!/usr/bin/env python3
"""Destroy & verify: delete run-owned stack even without local inventory; unknown != clean (#13, #21)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent.parent.parent
for p in (str(SCRIPTS_DIR), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from common import (  # noqa: E402
    ensure_run_id,
    inventory_path,
    read_inventory_optional,
    redact_account_ids,
    require_aws_cli,
    stack_name,
)
from verify_clean import EXPECTED_OUTPUT_KEYS, is_not_found_error  # noqa: E402


def _run_aws(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["aws", *args], capture_output=True, text=True, check=False)


def _is_not_found(proc: subprocess.CompletedProcess[str]) -> bool:
    return is_not_found_error(proc)


def destroy_stack(run_id: str, region: str = "", skip_verify: bool = False, redact: bool = False) -> dict[str, Any]:
    require_aws_cli()
    inv_file = inventory_path(run_id)
    inv = read_inventory_optional(run_id)
    sname = (inv or {}).get("stack_name") or stack_name(run_id)
    eff_region = region or (inv or {}).get("region") or "us-west-2"

    print(f"Destroying stack {sname} in {eff_region} for run {run_id}", file=sys.stderr)
    desc = _run_aws(["cloudformation", "describe-stacks", "--stack-name", sname, "--region", eff_region, "--output", "json"])
    if desc.returncode != 0 and inv is None:
        raise SystemExit(
            f"No local run inventory at {inv_file} and no CloudFormation stack '{sname}' found in {eff_region}."
        )

    stack_id = (inv or {}).get("stack_id") or ""
    if desc.returncode == 0:
        stacks = json.loads(desc.stdout).get("Stacks", [])
        if stacks:
            stack_id = stacks[0].get("StackId", stack_id)
            status = stacks[0].get("StackStatus", "")
            # Delete stacks in any non-deleted state including ROLLBACK_COMPLETE and ROLLBACK_FAILED (#13).
            if status != "DELETE_COMPLETE":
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
            "stack_id": stack_id,
            "region": eff_region,
            "skipped_verify": True,
            "clean": None,
        }

    checks: list[dict[str, Any]] = []
    remaining: list[dict[str, str]] = []
    outputs = (inv or {}).get("outputs") or {}

    def record_absent(rtype: str, rid: str, proc: subprocess.CompletedProcess[str]) -> None:
        if proc.returncode == 0:
            remaining.append({"type": rtype, "id": rid})
            checks.append({"type": rtype, "resource": rid, "status": "present", "absent": False})
        elif _is_not_found(proc):
            checks.append({"type": rtype, "resource": rid, "status": "absent", "absent": True})
        else:
            # Unknown error is NOT clean per lifecycle contract
            err_msg = (proc.stderr or proc.stdout).strip()
            remaining.append({"type": rtype, "id": rid, "error": err_msg})
            checks.append({"type": rtype, "resource": rid, "status": "unknown", "absent": False, "error": err_msg})

    def record_missing_output(rtype: str, out_key: str) -> None:
        err_msg = f"Expected output '{out_key}' missing from inventory; cannot prove absence"
        remaining.append({"type": rtype, "id": f"<missing:{out_key}>", "error": err_msg})
        checks.append(
            {"type": rtype, "resource": f"<missing:{out_key}>", "status": "unknown", "absent": False, "error": err_msg}
        )

    # 1. CloudFormation stack
    record_absent(
        "AWS::CloudFormation::Stack",
        sname,
        _run_aws(["cloudformation", "describe-stacks", "--stack-name", sname, "--region", eff_region]),
    )

    # 2. Lambda functions & CloudWatch Log Groups (missing outputs recorded as unknown, never skipped - #21)
    for out_key in ("lambda_name", "web_lambda_name"):
        fn_name = (outputs.get(out_key) or "").strip()
        if fn_name:
            record_absent(
                "AWS::Lambda::Function",
                fn_name,
                _run_aws(["lambda", "get-function", "--function-name", fn_name, "--region", eff_region]),
            )
        else:
            record_missing_output("AWS::Lambda::Function", out_key)

    for lg_key in ("log_group_name", "web_log_group_name"):
        lg_name = (outputs.get(lg_key) or "").strip()
        if not lg_name:
            record_missing_output("AWS::Logs::LogGroup", lg_key)
            continue
        lg_proc = _run_aws(
            [
                "logs",
                "describe-log-groups",
                "--log-group-name-prefix",
                lg_name,
                "--region",
                eff_region,
                "--output",
                "json",
            ]
        )
        if lg_proc.returncode == 0:
            groups = json.loads(lg_proc.stdout).get("logGroups", [])
            present = any(g.get("logGroupName") == lg_name for g in groups)
            if present:
                remaining.append({"type": "AWS::Logs::LogGroup", "id": lg_name})
            checks.append(
                {
                    "type": "AWS::Logs::LogGroup",
                    "resource": lg_name,
                    "status": "present" if present else "absent",
                    "absent": not present,
                }
            )
        else:
            err = (lg_proc.stderr or lg_proc.stdout).strip()
            remaining.append({"type": "AWS::Logs::LogGroup", "id": lg_name, "error": err})
            checks.append(
                {"type": "AWS::Logs::LogGroup", "resource": lg_name, "status": "unknown", "absent": False, "error": err}
            )

    # 3. Deterministic 5 IAM roles (checked even when stack_resources list is empty)
    role_names = [
        item["PhysicalId"]
        for item in (inv or {}).get("stack_resources", [])
        if item.get("Type") == "AWS::IAM::Role" and item.get("PhysicalId")
    ]
    if not role_names:
        role_names = [f"acms-{suffix}-{run_id}" for suffix in ("caller", "harness", "gateway", "lambda", "webapp")]
    for role in role_names:
        record_absent("AWS::IAM::Role", role, _run_aws(["iam", "get-role", "--role-name", role]))

    # 4. API Gateway HTTP API, Cognito User Pool, DynamoDB Table
    for out_key, rtype, cmd_fn in (
        ("web_api_id", "AWS::ApiGatewayV2::Api", lambda v: ["apigatewayv2", "get-api", "--api-id", v, "--region", eff_region]),
        (
            "user_pool_id",
            "AWS::Cognito::UserPool",
            lambda v: ["cognito-idp", "describe-user-pool", "--user-pool-id", v, "--region", eff_region],
        ),
        (
            "ledger_table_name",
            "AWS::DynamoDB::Table",
            lambda v: ["dynamodb", "describe-table", "--table-name", v, "--region", eff_region],
        ),
    ):
        val = (outputs.get(out_key) or "").strip()
        if val:
            record_absent(rtype, val, _run_aws(cmd_fn(val)))
        else:
            record_missing_output(rtype, out_key)

    # 5. AgentCore Harness, Gateway, PolicyEngine + service-created Harness runtime log group (#21)
    harness_id = (outputs.get("harness_id") or "").strip()
    if harness_id:
        record_absent(
            "AWS::BedrockAgentCore::Harness",
            harness_id,
            _run_aws(["bedrock-agentcore-control", "get-harness", "--harness-id", harness_id, "--region", eff_region]),
        )
        prefix = f"/aws/bedrock-agentcore/runtimes/harness_{harness_id.split('-')[0]}"
        hl_proc = _run_aws(
            [
                "logs",
                "describe-log-groups",
                "--log-group-name-prefix",
                prefix,
                "--region",
                eff_region,
                "--output",
                "json",
            ]
        )
        if hl_proc.returncode != 0:
            err = (hl_proc.stderr or hl_proc.stdout).strip()
            remaining.append({"type": "AWS::Logs::LogGroup(AgentCore)", "id": f"{prefix}*", "error": err})
            checks.append(
                {
                    "type": "AWS::Logs::LogGroup(AgentCore)",
                    "resource": f"{prefix}*",
                    "status": "unknown",
                    "absent": False,
                    "error": err,
                }
            )
        else:
            delete_errors: list[str] = []
            for g in json.loads(hl_proc.stdout).get("logGroups", []):
                gname = g.get("logGroupName", "")
                if gname:
                    del_lg = _run_aws(["logs", "delete-log-group", "--log-group-name", gname, "--region", eff_region])
                    if del_lg.returncode != 0 and not _is_not_found(del_lg):
                        delete_errors.append(f"{gname}: {(del_lg.stderr or del_lg.stdout).strip()}")
            recheck = _run_aws(
                [
                    "logs",
                    "describe-log-groups",
                    "--log-group-name-prefix",
                    prefix,
                    "--region",
                    eff_region,
                    "--output",
                    "json",
                ]
            )
            if recheck.returncode != 0:
                err = (recheck.stderr or recheck.stdout).strip()
                if delete_errors:
                    err = f"delete errors: {'; '.join(delete_errors)} | recheck: {err}"
                remaining.append({"type": "AWS::Logs::LogGroup(AgentCore)", "id": f"{prefix}*", "error": err})
                checks.append(
                    {
                        "type": "AWS::Logs::LogGroup(AgentCore)",
                        "resource": f"{prefix}*",
                        "status": "unknown",
                        "absent": False,
                        "error": err,
                    }
                )
            else:
                still = json.loads(recheck.stdout).get("logGroups", [])
                if still:
                    remaining.append({"type": "AWS::Logs::LogGroup(AgentCore)", "id": still[0]["logGroupName"]})
                    checks.append(
                        {
                            "type": "AWS::Logs::LogGroup(AgentCore)",
                            "resource": f"{prefix}*",
                            "status": "present",
                            "absent": False,
                        }
                    )
                elif delete_errors:
                    err = "; ".join(delete_errors)
                    remaining.append({"type": "AWS::Logs::LogGroup(AgentCore)", "id": f"{prefix}*", "error": err})
                    checks.append(
                        {
                            "type": "AWS::Logs::LogGroup(AgentCore)",
                            "resource": f"{prefix}*",
                            "status": "unknown",
                            "absent": False,
                            "error": err,
                        }
                    )
                else:
                    checks.append(
                        {
                            "type": "AWS::Logs::LogGroup(AgentCore)",
                            "resource": f"{prefix}*",
                            "status": "absent",
                            "absent": True,
                        }
                    )
    else:
        record_missing_output("AWS::BedrockAgentCore::Harness", "harness_id")
        record_missing_output("AWS::Logs::LogGroup(AgentCore)", "harness_id")

    for out_key, rtype, cmd_fn in (
        (
            "gateway_id",
            "AWS::BedrockAgentCore::Gateway",
            lambda v: ["bedrock-agentcore-control", "get-gateway", "--gateway-identifier", v, "--region", eff_region],
        ),
        (
            "policy_engine_id",
            "AWS::BedrockAgentCore::PolicyEngine",
            lambda v: [
                "bedrock-agentcore-control",
                "get-policy-engine",
                "--policy-engine-id",
                v,
                "--region",
                eff_region,
            ],
        ),
    ):
        val = (outputs.get(out_key) or "").strip()
        if val:
            record_absent(rtype, val, _run_aws(cmd_fn(val)))
        else:
            record_missing_output(rtype, out_key)

    expected_min_checks = 1 + len(EXPECTED_OUTPUT_KEYS) + 5 + 1  # stack + 10 outputs + 5 roles + harness log group = 17
    all_absent = all(c.get("status") == "absent" for c in checks)
    clean = (len(remaining) == 0) and (len(checks) >= expected_min_checks) and all_absent

    receipt: dict[str, Any] = {
        "stage": "Destroy & verify",
        "run_id": run_id,
        "stack_name": sname,
        "stack_id": stack_id,
        "region": eff_region,
        "label": "LIVE destroy receipt (operator-run)",
        "live_verified_by_repo": False,
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "expected_min_checks": expected_min_checks,
        "checks": checks,
        "remaining": remaining,
        "clean": clean,
    }

    if clean and inv is not None:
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
        print("ERROR: resources remain or checks are unknown after destroy; cleanup is NOT clean.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
