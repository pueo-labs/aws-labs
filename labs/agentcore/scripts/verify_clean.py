#!/usr/bin/env python3
"""Independent read-only post-destroy inventory verifier for labs/agentcore (#1, #10).

Works without local inventory, inspects only resources owned by RunId (never
touches unowned resources), and classifies every check into absent | present |
unknown via shared classify_teardown where unknown is NEVER clean.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

LAB_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = LAB_ROOT.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.aws_labs_core.lifecycle import (
    classify_teardown,
    ensure_run_id,
    read_inventory_optional,
    redact_account_ids,
)

_NOT_FOUND_CODES = (
    "ResourceNotFoundException",
    "NoSuchEntity",
    "NotFoundException",
    "ValidationError",
    "EntityNotFoundException",
)


def _default_run_aws(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["aws", *args], capture_output=True, text=True, check=False)


def _is_not_found(proc: subprocess.CompletedProcess[str]) -> bool:
    if proc.returncode == 0:
        return False
    combined = proc.stderr + proc.stdout
    if any(code in combined for code in _NOT_FOUND_CODES):
        return True
    lower = combined.lower()
    return "does not exist" in lower or "cannot be found" in lower


def verify_clean(
    run_id: str,
    region: str = "us-west-2",
    *,
    redact: bool = False,
    aws_runner: Callable[[list[str]], subprocess.CompletedProcess[str]] = _default_run_aws,
    require_cli: bool = True,
) -> dict[str, Any]:
    if require_cli and shutil.which("aws") is None:
        raise SystemExit("aws CLI not found. Install AWS CLI v2 before live sandbox steps.")

    clean_run_id = ensure_run_id(run_id)
    inv = read_inventory_optional(LAB_ROOT, clean_run_id)
    sname = (inv or {}).get("stack_name") or f"eqdesk-{clean_run_id.lower()}"
    eff_region = region or (inv or {}).get("region") or "us-west-2"

    observations: list[dict[str, Any]] = []
    expected_keys: set[str] = set()

    def record(key: str, rtype: str, resource: str, status: str, error: str = "") -> None:
        expected_keys.add(key)
        entry: dict[str, Any] = {"key": key, "type": rtype, "resource": resource, "status": status}
        if error:
            entry["error"] = error
        observations.append(entry)

    # 1. CloudFormation stack
    st = aws_runner(["cloudformation", "describe-stacks", "--stack-name", sname, "--region", eff_region])
    if st.returncode == 0:
        record(f"AWS::CloudFormation::Stack:{sname}", "AWS::CloudFormation::Stack", sname, "present")
    elif _is_not_found(st):
        record(f"AWS::CloudFormation::Stack:{sname}", "AWS::CloudFormation::Stack", sname, "absent")
    else:
        record(f"AWS::CloudFormation::Stack:{sname}", "AWS::CloudFormation::Stack", sname, "unknown", (st.stderr or st.stdout).strip())

    # 2. Lambda function
    fn_name = f"eqdesk-tools-{clean_run_id}"
    fn = aws_runner(["lambda", "get-function", "--function-name", fn_name, "--region", eff_region])
    if fn.returncode == 0:
        record(f"AWS::Lambda::Function:{fn_name}", "AWS::Lambda::Function", fn_name, "present")
    elif _is_not_found(fn):
        record(f"AWS::Lambda::Function:{fn_name}", "AWS::Lambda::Function", fn_name, "absent")
    else:
        record(f"AWS::Lambda::Function:{fn_name}", "AWS::Lambda::Function", fn_name, "unknown", (fn.stderr or fn.stdout).strip())

    # 3. CloudWatch LogGroup
    lg_name = f"/aws/lambda/eqdesk-tools-{clean_run_id}"
    lg = aws_runner(["logs", "describe-log-groups", "--log-group-name-prefix", lg_name, "--region", eff_region, "--output", "json"])
    if lg.returncode != 0:
        record(f"AWS::Logs::LogGroup:{lg_name}", "AWS::Logs::LogGroup", lg_name, "unknown", (lg.stderr or lg.stdout).strip())
    else:
        groups = [g.get("logGroupName") for g in json.loads(lg.stdout).get("logGroups", [])]
        record(f"AWS::Logs::LogGroup:{lg_name}", "AWS::Logs::LogGroup", lg_name, "present" if lg_name in groups else "absent")

    # 4. Owned IAM roles (4 separate least-privilege roles; never inspect unowned roles)
    for role_prefix in ("eqdesk-caller", "eqdesk-harness", "eqdesk-gateway", "eqdesk-lambda"):
        rname = f"{role_prefix}-{clean_run_id}"
        rp = aws_runner(["iam", "get-role", "--role-name", rname])
        if rp.returncode == 0:
            record(f"AWS::IAM::Role:{rname}", "AWS::IAM::Role", rname, "present")
        elif _is_not_found(rp):
            record(f"AWS::IAM::Role:{rname}", "AWS::IAM::Role", rname, "absent")
        else:
            record(f"AWS::IAM::Role:{rname}", "AWS::IAM::Role", rname, "unknown", (rp.stderr or rp.stdout).strip())

    # 5. AgentCore Gateway / PolicyEngine scoped strictly by RunId name
    gw_name = f"eqdesk-gw-{clean_run_id}"
    gw = aws_runner(["bedrock-agentcore-control", "list-gateways", "--region", eff_region, "--output", "json"])
    if gw.returncode != 0:
        record(f"AWS::BedrockAgentCore::Gateway:{gw_name}", "AWS::BedrockAgentCore::Gateway", gw_name, "unknown", (gw.stderr or gw.stdout).strip())
    else:
        items = json.loads(gw.stdout).get("items", [])
        present = any(i.get("name") == gw_name for i in items)
        record(f"AWS::BedrockAgentCore::Gateway:{gw_name}", "AWS::BedrockAgentCore::Gateway", gw_name, "present" if present else "absent")

    pe_name = f"EqDeskPolicy{clean_run_id}"
    pe = aws_runner(["bedrock-agentcore-control", "list-policy-engines", "--region", eff_region, "--output", "json"])
    if pe.returncode != 0:
        record(f"AWS::BedrockAgentCore::PolicyEngine:{pe_name}", "AWS::BedrockAgentCore::PolicyEngine", pe_name, "unknown", (pe.stderr or pe.stdout).strip())
    else:
        items = json.loads(pe.stdout).get("policyEngines", [])
        present = any(i.get("name") == pe_name for i in items)
        record(f"AWS::BedrockAgentCore::PolicyEngine:{pe_name}", "AWS::BedrockAgentCore::PolicyEngine", pe_name, "present" if present else "absent")

    summary = classify_teardown(observations, expected_keys)
    receipt = {
        "stage": "Independent post-destroy inventory (read-only)",
        "lab": "agentcore",
        "run_id": clean_run_id,
        "stack_name": sname,
        "region": eff_region,
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "observations": observations,
        "present": summary["present"],
        "unknown": summary["unknown"],
        "missing_expected": summary["missing_expected"],
        "clean": summary["clean"],
    }
    if redact:
        receipt = json.loads(redact_account_ids(json.dumps(receipt)))
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description="Independent read-only teardown verifier for labs/agentcore")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--region", default="us-west-2")
    parser.add_argument("--redact", action="store_true")
    args = parser.parse_args()
    receipt = verify_clean(args.run_id, args.region, redact=args.redact)
    print(json.dumps(receipt, indent=2))
    return 0 if receipt["clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
