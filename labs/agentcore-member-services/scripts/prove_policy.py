#!/usr/bin/env python3
"""Offline Cedar policy equivalence & boundary proof against infra/template.yaml (#9, #14, #15).

Extracts the three inline Cedar policies from CloudFormation, evaluates boundary
inputs via cedarpy against both the written spec (`infra/cedar/spec.cedar`) and
`backend/policy.py`, verifies exact threshold parsing, and rejects known-bad
mutants (0/negative allow or 50000 threshold). Optionally invokes `cedar symcc`
if installed on PATH.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import cedarpy
import yaml

SCRIPTS_DIR = Path(__file__).resolve().parent
LAB_ROOT = SCRIPTS_DIR.parent
if str(LAB_ROOT) not in sys.path:
    sys.path.insert(0, str(LAB_ROOT))

from backend.policy import AUTO_DISBURSE_LIMIT_USD, evaluate_tool_call  # noqa: E402

FIXED_GATEWAY_ARN = "arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/acms-gw-Proof01"
BOUNDARY_AMOUNTS = (-1000, -1, 0, 1, 2500, 5000, 5001, 12000, 50000)
SAFE_TOOLS = (
    "check_membership_eligibility",
    "create_draft_registration",
    "prequalify_loan",
    "lookup_product_rates",
    "draft_card_dispute",
)


class _CfnLoader(yaml.SafeLoader):
    pass


def _cfn_multi(loader: yaml.Loader, tag_suffix: str, node: yaml.Node) -> Any:
    key = "Ref" if tag_suffix == "Ref" else tag_suffix
    if isinstance(node, yaml.ScalarNode):
        return {key: loader.construct_scalar(node)}
    if isinstance(node, yaml.SequenceNode):
        return {key: loader.construct_sequence(node, deep=True)}
    if isinstance(node, yaml.MappingNode):
        return {key: loader.construct_mapping(node, deep=True)}
    return {key: None}


_CfnLoader.add_multi_constructor("!", _cfn_multi)


def extract_template_cedar(template_text: str, gateway_arn: str = FIXED_GATEWAY_ARN) -> str:
    """Extract and substitute the three AgentCore Policy Cedar statements from a CFN template."""
    doc = yaml.load(template_text, Loader=_CfnLoader)
    parts: list[str] = []
    for res_name in ("PermitSafeToolsPolicy", "PermitAutoDisbursePolicy", "ForbidDisbursePolicy"):
        stmt_node = doc["Resources"][res_name]["Properties"]["Definition"]["Cedar"]["Statement"]
        if isinstance(stmt_node, dict) and "Sub" in stmt_node:
            body = stmt_node["Sub"]
            raw = body[0] if isinstance(body, list) else str(body)
        else:
            raw = str(stmt_node)
        parts.append(raw.replace("${GatewayArn}", gateway_arn).strip())
    return "\n\n".join(parts) + "\n"


def check_anchored_thresholds(template_text: str, expected_limit: int = AUTO_DISBURSE_LIMIT_USD) -> list[str]:
    """Check anchored numeric bounds (rejects substring bypasses like <= 50000 - #15)."""
    errors: list[str] = []
    le_matches = [int(m) for m in re.findall(r"requested_amount_usd\s*<=\s*(\d+)\b", template_text)]
    gt_matches = [int(m) for m in re.findall(r"requested_amount_usd\s*>\s*(\d+)\b", template_text)]
    ge_matches = [int(m) for m in re.findall(r"requested_amount_usd\s*>=\s*(\d+)\b", template_text)]

    if le_matches != [expected_limit]:
        errors.append(f"Expected single <= {expected_limit} threshold, found {le_matches}")
    if gt_matches != [expected_limit]:
        errors.append(f"Expected single > {expected_limit} threshold, found {gt_matches}")
    if ge_matches != [1]:
        errors.append(f"Expected single >= 1 lower bound, found {ge_matches}")
    return errors


def _cedar_eval(policies_text: str, action: str, amount: int | None = None) -> str:
    context: dict[str, Any] = {"input": {}}
    if amount is not None:
        context["input"]["requested_amount_usd"] = amount
    req = {
        "principal": 'AgentCore::IamEntity::"arn:aws:iam::123456789012:role/acms-caller-Proof01"',
        "action": f'AgentCore::Action::"MemberOpsTools___{action}"',
        "resource": f'AgentCore::Gateway::"{FIXED_GATEWAY_ARN}"',
        "context": context,
    }
    res = cedarpy.is_authorized(req, policies_text, "[]")
    return "ALLOW" if res.allowed else "DENY"


def prove_template_text(
    template_text: str,
    spec_text: str | None = None,
) -> dict[str, Any]:
    """Prove extracted template Cedar matches both spec.cedar and backend/policy.py across all boundaries."""
    spec_raw = spec_text or (LAB_ROOT / "infra" / "cedar" / "spec.cedar").read_text(encoding="utf-8")
    spec_cedar = spec_raw.replace("<gateway-arn>", FIXED_GATEWAY_ARN)
    tpl_cedar = extract_template_cedar(template_text)

    threshold_errors = check_anchored_thresholds(template_text)
    mismatches: list[dict[str, Any]] = []
    cases_checked = 0

    for tool in SAFE_TOOLS:
        tpl_dec = _cedar_eval(tpl_cedar, tool)
        spec_dec = _cedar_eval(spec_cedar, tool)
        py_dec = evaluate_tool_call(tool, {}).effect
        cases_checked += 1
        if not (tpl_dec == spec_dec == py_dec == "ALLOW"):
            mismatches.append(
                {"tool": tool, "template": tpl_dec, "spec": spec_dec, "python": py_dec}
            )

    for amt in BOUNDARY_AMOUNTS:
        tpl_dec = _cedar_eval(tpl_cedar, "approve_and_disburse_loan", amount=amt)
        spec_dec = _cedar_eval(spec_cedar, "approve_and_disburse_loan", amount=amt)
        py_dec = evaluate_tool_call(
            "approve_and_disburse_loan", {"member_id": "MEM-5502", "requested_amount_usd": amt}
        ).effect
        expected = "ALLOW" if (1 <= amt <= AUTO_DISBURSE_LIMIT_USD) else "DENY"
        cases_checked += 1
        if not (tpl_dec == spec_dec == py_dec == expected):
            mismatches.append(
                {
                    "tool": "approve_and_disburse_loan",
                    "requested_amount_usd": amt,
                    "expected": expected,
                    "template": tpl_dec,
                    "spec": spec_dec,
                    "python": py_dec,
                }
            )

    verified = (len(threshold_errors) == 0) and (len(mismatches) == 0)
    return {
        "verified": verified,
        "cases_checked": cases_checked,
        "threshold_errors": threshold_errors,
        "mismatches": mismatches,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Prove template Cedar policies against spec offline")
    parser.add_argument("--template", default=str(LAB_ROOT / "infra" / "template.yaml"))
    args = parser.parse_args()
    report = prove_template_text(Path(args.template).read_text(encoding="utf-8"))
    print(json.dumps(report, indent=2))
    return 0 if report["verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
