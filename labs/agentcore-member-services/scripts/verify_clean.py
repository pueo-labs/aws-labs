#!/usr/bin/env python3
"""Read-only teardown verifier without requiring a local inventory (#10, #21).

Classifies every expected stack resource and service-owned AgentCore child into
absent | present | unknown. Any present, unknown, or missing expected check
marks clean = False.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent.parent.parent
for p in (str(SCRIPTS_DIR), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from common import (  # noqa: E402
    ensure_run_id,
    read_inventory_optional,
    redact_account_ids,
    require_aws_cli,
    stack_name,
)

from shared.aws_labs_core.lifecycle import classify_teardown  # noqa: E402

EXPECTED_OUTPUT_KEYS = (
    "lambda_name",
    "web_lambda_name",
    "log_group_name",
    "web_log_group_name",
    "web_api_id",
    "user_pool_id",
    "ledger_table_name",
    "harness_id",
    "gateway_id",
    "policy_engine_id",
)

EXPECTED_IAM_ROLE_COUNT = 5

_NOT_FOUND_CODES = (
    "ResourceNotFoundException",
    "NoSuchEntity",
    "NotFoundException",
    "ValidationError",
    "EntityNotFoundException",
)


def _default_run_aws(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["aws", *args], capture_output=True, text=True, check=False)


def is_not_found_error(proc: subprocess.CompletedProcess[str]) -> bool:
    """Key primarily on structured AWS error codes rather than overly broad substrings."""
    if proc.returncode == 0:
        return False
    combined = proc.stderr + proc.stdout
    if any(code in combined for code in _NOT_FOUND_CODES):
        return True
    lower = combined.lower()
    return "does not exist" in lower or "cannot be found" in lower


def classify(observations: list[dict[str, Any]], expected_keys: set[str] | list[str]) -> dict[str, Any]:
    """Pure 3-valued teardown classifier: unknown or missing expected check is NEVER clean."""
    return classify_teardown(observations, expected_keys)


def verify_clean(
    run_id: str,
    region: str = "us-west-2",
    *,
    stack_id_hint: str = "",
    redact: bool = False,
    aws_runner: Callable[[list[str]], subprocess.CompletedProcess[str]] = _default_run_aws,
    require_cli: bool = True,
) -> dict[str, Any]:
    if require_cli:
        require_aws_cli()

    inv = read_inventory_optional(run_id)
    sname = (inv or {}).get("stack_name") or stack_name(run_id)
    eff_region = region or (inv or {}).get("region") or "us-west-2"
    stack_id = stack_id_hint or (inv or {}).get("stack_id") or ""
    outputs = (inv or {}).get("outputs") or {}

    observations: list[dict[str, Any]] = []
    expected_keys: set[str] = {
        f"AWS::CloudFormation::Stack:{sname}",
        f"AWS::BedrockAgentCore::HarnessList:{run_id}",
        f"AWS::BedrockAgentCore::WorkloadIdentityList:{run_id}",
    }
    for out_key in EXPECTED_OUTPUT_KEYS:
        expected_keys.add(f"output:{out_key}")

    def check_absent(key: str, rtype: str, rid: str, proc: subprocess.CompletedProcess[str]) -> None:
        if proc.returncode == 0:
            observations.append({"key": key, "type": rtype, "resource": rid, "status": "present"})
        elif is_not_found_error(proc):
            observations.append({"key": key, "type": rtype, "resource": rid, "status": "absent"})
        else:
            observations.append(
                {
                    "key": key,
                    "type": rtype,
                    "resource": rid,
                    "status": "unknown",
                    "error": (proc.stderr or proc.stdout).strip(),
                }
            )

    # 1. CloudFormation stack
    check_absent(
        f"AWS::CloudFormation::Stack:{sname}",
        "AWS::CloudFormation::Stack",
        sname,
        aws_runner(["cloudformation", "describe-stacks", "--stack-name", sname, "--region", eff_region]),
    )

    # 2. If stack_id is known, verify list-stack-resources has no DELETE_SKIPPED / DELETE_FAILED rows
    if stack_id:
        sr_key = f"AWS::CloudFormation::StackResources:{stack_id}"
        expected_keys.add(sr_key)
        lr = aws_runner(
            ["cloudformation", "list-stack-resources", "--stack-name", stack_id, "--region", eff_region, "--output", "json"]
        )
        if lr.returncode != 0:
            observations.append(
                {
                    "key": sr_key,
                    "type": "AWS::CloudFormation::StackResources",
                    "resource": stack_id,
                    "status": "unknown",
                    "error": (lr.stderr or lr.stdout).strip(),
                }
            )
        else:
            rows = json.loads(lr.stdout).get("StackResourceSummaries", [])
            retained = [
                r for r in rows if r.get("ResourceStatus") in ("DELETE_SKIPPED", "DELETE_FAILED", "CREATE_COMPLETE")
            ]
            observations.append(
                {
                    "key": sr_key,
                    "type": "AWS::CloudFormation::StackResources",
                    "resource": stack_id,
                    "status": "present" if retained else "absent",
                    "retained_resources": [r.get("LogicalResourceId") for r in retained],
                }
            )

    # 3. Expected output-addressed resources (missing output -> unknown, NEVER skipped!)
    def check_output_resource(out_key: str, rtype: str, cmd_builder: Callable[[str], list[str]]) -> None:
        key = f"output:{out_key}"
        val = (outputs.get(out_key) or "").strip()
        if not val:
            observations.append(
                {
                    "key": key,
                    "type": rtype,
                    "resource": f"<missing:{out_key}>",
                    "status": "unknown",
                    "error": f"Required stack output '{out_key}' missing from inventory",
                }
            )
            return
        check_absent(key, rtype, val, aws_runner(cmd_builder(val)))

    check_output_resource(
        "lambda_name",
        "AWS::Lambda::Function",
        lambda v: ["lambda", "get-function", "--function-name", v, "--region", eff_region],
    )
    check_output_resource(
        "web_lambda_name",
        "AWS::Lambda::Function",
        lambda v: ["lambda", "get-function", "--function-name", v, "--region", eff_region],
    )

    for lg_key in ("log_group_name", "web_log_group_name"):
        key = f"output:{lg_key}"
        lg_name = (outputs.get(lg_key) or "").strip()
        if not lg_name:
            observations.append(
                {
                    "key": key,
                    "type": "AWS::Logs::LogGroup",
                    "resource": f"<missing:{lg_key}>",
                    "status": "unknown",
                    "error": f"Required stack output '{lg_key}' missing from inventory",
                }
            )
            continue
        lg_proc = aws_runner(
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
        if lg_proc.returncode != 0:
            observations.append(
                {
                    "key": key,
                    "type": "AWS::Logs::LogGroup",
                    "resource": lg_name,
                    "status": "unknown",
                    "error": (lg_proc.stderr or lg_proc.stdout).strip(),
                }
            )
        else:
            groups = json.loads(lg_proc.stdout).get("logGroups", [])
            present = any(g.get("logGroupName") == lg_name for g in groups)
            observations.append(
                {
                    "key": key,
                    "type": "AWS::Logs::LogGroup",
                    "resource": lg_name,
                    "status": "present" if present else "absent",
                }
            )

    check_output_resource(
        "web_api_id",
        "AWS::ApiGatewayV2::Api",
        lambda v: ["apigatewayv2", "get-api", "--api-id", v, "--region", eff_region],
    )
    check_output_resource(
        "user_pool_id",
        "AWS::Cognito::UserPool",
        lambda v: ["cognito-idp", "describe-user-pool", "--user-pool-id", v, "--region", eff_region],
    )
    check_output_resource(
        "ledger_table_name",
        "AWS::DynamoDB::Table",
        lambda v: ["dynamodb", "describe-table", "--table-name", v, "--region", eff_region],
    )
    check_output_resource(
        "harness_id",
        "AWS::BedrockAgentCore::Harness",
        lambda v: ["bedrock-agentcore-control", "get-harness", "--harness-id", v, "--region", eff_region],
    )
    check_output_resource(
        "gateway_id",
        "AWS::BedrockAgentCore::Gateway",
        lambda v: ["bedrock-agentcore-control", "get-gateway", "--gateway-identifier", v, "--region", eff_region],
    )
    check_output_resource(
        "policy_engine_id",
        "AWS::BedrockAgentCore::PolicyEngine",
        lambda v: ["bedrock-agentcore-control", "get-policy-engine", "--policy-engine-id", v, "--region", eff_region],
    )

    # 4. Expected 5 deterministic IAM roles
    for suffix in ("caller", "harness", "gateway", "lambda", "webapp"):
        role_name = f"acms-{suffix}-{run_id}"
        rkey = f"AWS::IAM::Role:{role_name}"
        expected_keys.add(rkey)
        check_absent(rkey, "AWS::IAM::Role", role_name, aws_runner(["iam", "get-role", "--role-name", role_name]))

    # 5. Service-created Harness runtime log group check (unknown on any failure)
    harness_id = (outputs.get("harness_id") or "").strip()
    if harness_id:
        hlg_key = f"AWS::Logs::LogGroup(AgentCore):{harness_id}"
        expected_keys.add(hlg_key)
        prefix = f"/aws/bedrock-agentcore/runtimes/harness_{harness_id.split('-')[0]}"
        hl_proc = aws_runner(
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
            observations.append(
                {
                    "key": hlg_key,
                    "type": "AWS::Logs::LogGroup(AgentCore)",
                    "resource": f"{prefix}*",
                    "status": "unknown",
                    "error": (hl_proc.stderr or hl_proc.stdout).strip(),
                }
            )
        else:
            still = json.loads(hl_proc.stdout).get("logGroups", [])
            observations.append(
                {
                    "key": hlg_key,
                    "type": "AWS::Logs::LogGroup(AgentCore)",
                    "resource": f"{prefix}*",
                    "status": "present" if still else "absent",
                }
            )

    # 6. Service-owned AgentCore children: list-harnesses & list-workload-identities filtered by exact RunId
    hl_list = aws_runner(["bedrock-agentcore-control", "list-harnesses", "--region", eff_region, "--output", "json"])
    if hl_list.returncode != 0:
        observations.append(
            {
                "key": f"AWS::BedrockAgentCore::HarnessList:{run_id}",
                "type": "AWS::BedrockAgentCore::HarnessList",
                "resource": f"AcmsHarness{run_id}",
                "status": "unknown",
                "error": (hl_list.stderr or hl_list.stdout).strip(),
            }
        )
    else:
        harnesses = json.loads(hl_list.stdout).get("harnesses", [])
        matching = [h for h in harnesses if h.get("name") == f"AcmsHarness{run_id}" or h.get("harnessName") == f"AcmsHarness{run_id}"]
        observations.append(
            {
                "key": f"AWS::BedrockAgentCore::HarnessList:{run_id}",
                "type": "AWS::BedrockAgentCore::HarnessList",
                "resource": f"AcmsHarness{run_id}",
                "status": "present" if matching else "absent",
            }
        )

    wi_list = aws_runner(["bedrock-agentcore-control", "list-workload-identities", "--region", eff_region, "--output", "json"])
    if wi_list.returncode != 0:
        observations.append(
            {
                "key": f"AWS::BedrockAgentCore::WorkloadIdentityList:{run_id}",
                "type": "AWS::BedrockAgentCore::WorkloadIdentityList",
                "resource": f"acms-gw-{run_id}",
                "status": "unknown",
                "error": (wi_list.stderr or wi_list.stdout).strip(),
            }
        )
    else:
        identities = json.loads(wi_list.stdout).get("workloadIdentities", [])
        gw_prefix = f"acms-gw-{run_id}"
        hr_prefix = f"AcmsHarness{run_id}"
        matching_wi = [
            w for w in identities if gw_prefix in str(w.get("name", "")) or hr_prefix in str(w.get("name", ""))
        ]
        observations.append(
            {
                "key": f"AWS::BedrockAgentCore::WorkloadIdentityList:{run_id}",
                "type": "AWS::BedrockAgentCore::WorkloadIdentityList",
                "resource": f"{gw_prefix}/*",
                "status": "present" if matching_wi else "absent",
            }
        )

    summary = classify(observations, expected_keys)
    receipt = {
        "stage": "Verify clean",
        "run_id": run_id,
        "stack_name": sname,
        "stack_id": stack_id,
        "region": eff_region,
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "observations": observations,
        "absent_count": len(summary["absent"]),
        "present": summary["present"],
        "unknown": summary["unknown"],
        "missing_expected": summary["missing_expected"],
        "expected_count": summary["expected_count"],
        "clean": summary["clean"],
    }
    if redact:
        receipt = json.loads(redact_account_ids(json.dumps(receipt)))
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only teardown verifier (unknown is not clean)")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--region", default="us-west-2")
    parser.add_argument("--stack-id", default="")
    parser.add_argument("--redact", action="store_true")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    run_id = ensure_run_id(args.run_id)
    receipt = verify_clean(run_id=run_id, region=args.region, stack_id_hint=args.stack_id, redact=args.redact)
    text = json.dumps(receipt, indent=2, sort_keys=True)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    return 0 if receipt["clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
