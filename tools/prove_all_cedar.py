#!/usr/bin/env python3
"""Repo-wide Cedar policy equivalence prover across ALL Cedar-governed labs (#1, #8, #9).

Extracts inline AWS::BedrockAgentCore::Policy Cedar statements directly from each
lab's infra/template.yaml and proves them via cedarpy in milliseconds against
boundary inputs and Python evaluators.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import cedarpy
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
LABS_DIR = REPO_ROOT / "labs"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

PLACEHOLDER_GW = "arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/gw-Proof01"
PRINCIPAL = 'AgentCore::IamEntity::"arn:aws:iam::123456789012:role/caller-Proof01"'


class _CfnLoader(yaml.SafeLoader):
    pass


for _tag in ("!Ref", "!Sub", "!GetAtt", "!Equals", "!If", "!Not", "!And", "!Or", "!Join"):
    _CfnLoader.add_constructor(
        _tag,
        lambda loader, node, t=_tag: {
            t: loader.construct_scalar(node)
            if isinstance(node, yaml.ScalarNode)
            else (
                loader.construct_sequence(node)
                if isinstance(node, yaml.SequenceNode)
                else loader.construct_mapping(node)
            )
        },
    )


def extract_inline_cedar(template_text: str) -> str:
    data = yaml.load(template_text, Loader=_CfnLoader)
    stmts: list[str] = []
    for res in (data.get("Resources") or {}).values():
        if not isinstance(res, dict) or res.get("Type") != "AWS::BedrockAgentCore::Policy":
            continue
        cedar = ((res.get("Properties") or {}).get("Definition") or {}).get("Cedar") or {}
        raw = cedar.get("Statement")
        if isinstance(raw, dict) and "!Sub" in raw:
            sub = raw["!Sub"]
            raw = sub[0] if isinstance(sub, list) else sub
        if isinstance(raw, str):
            stmts.append(raw.replace("${GatewayArn}", PLACEHOLDER_GW).strip())
    return "\n\n".join(stmts)


def prove_strands_lakehouse(template_text: str | None = None) -> dict[str, Any]:
    tpl = template_text if template_text is not None else (LABS_DIR / "strands-agentcore-lakehouse" / "infra" / "template.yaml").read_text(encoding="utf-8")
    cedar_src = extract_inline_cedar(tpl)
    sys.path.insert(0, str(LABS_DIR / "strands-agentcore-lakehouse" / "src"))
    from supply_agent import evaluate_cedar_reorder_policy  # type: ignore[import-not-found]

    cases = [
        ("approved_zone", -1, False),
        ("approved_zone", 0, False),
        ("approved_zone", 1, True),
        ("approved_zone", 120, True),
        ("approved_zone", 500, True),
        ("approved_zone", 501, False),
        ("embargoed_zone", 50, False),
        ("", 10, False),
    ]
    mismatches = []
    for zone, qty, expected in cases:
        req = {
            "principal": PRINCIPAL,
            "action": 'AgentCore::Action::"AtlasSupplyTools___stream_reorder_event"',
            "resource": f'AgentCore::Gateway::"{PLACEHOLDER_GW}"',
            "context": {"input": {"sku": "SERVO-AX9", "warehouse_zone": zone, "quantity": qty}},
        }
        cfn_ok = cedarpy.is_authorized(req, cedar_src, "[]").allowed
        py_ok = evaluate_cedar_reorder_policy(zone, qty)["decision"] == "ALLOW"
        if not (cfn_ok == py_ok == expected):
            mismatches.append({"zone": zone, "qty": qty, "expected": expected, "cfn": cfn_ok, "python": py_ok})
    return {"lab": "strands-agentcore-lakehouse", "verified": not mismatches, "cases_checked": len(cases), "mismatches": mismatches}


def prove_regulated_claims_copilot(template_text: str | None = None) -> dict[str, Any]:
    tpl = template_text if template_text is not None else (LABS_DIR / "regulated-claims-copilot" / "infra" / "template.yaml").read_text(encoding="utf-8")
    cedar_src = extract_inline_cedar(tpl)
    cases = [
        ("approved", "VALID", -10, False),
        ("approved", "VALID", 0, False),
        ("approved", "VALID", 1, True),
        ("approved", "VALID", 1850, True),
        ("approved", "VALID", 5000, True),
        ("approved", "VALID", 5001, False),
        ("approved", "INVALID", 1850, False),
        ("approved", "SATISFIABLE", 1850, False),
        ("unlicensed_region", "VALID", 900, False),
    ]
    mismatches = []
    for jur, finding, payout, expected in cases:
        req = {
            "principal": PRINCIPAL,
            "action": 'AgentCore::Action::"VanguardClaimsTools___settle_verified_claim"',
            "resource": f'AgentCore::Gateway::"{PLACEHOLDER_GW}"',
            "context": {"input": {"claim_id": "CLM-1", "jurisdiction": jur, "reasoning_finding": finding, "payout_usd": payout}},
        }
        cfn_ok = cedarpy.is_authorized(req, cedar_src, "[]").allowed
        if cfn_ok != expected:
            mismatches.append({"jurisdiction": jur, "finding": finding, "payout": payout, "expected": expected, "cfn": cfn_ok})
    return {"lab": "regulated-claims-copilot", "verified": not mismatches, "cases_checked": len(cases), "mismatches": mismatches}


def prove_gateway_traffic_governance(template_text: str | None = None) -> dict[str, Any]:
    tpl = (
        template_text
        if template_text is not None
        else (LABS_DIR / "agentcore-gateway-traffic-governance" / "infra" / "template.yaml").read_text(encoding="utf-8")
    )
    cedar_src = extract_inline_cedar(tpl)
    sys.path.insert(0, str(LABS_DIR / "agentcore-gateway-traffic-governance" / "src"))
    from traffic_governor import evaluate_cedar_credit_policy  # type: ignore[import-not-found]

    cases = [
        ("enterprise", -10, False),
        ("enterprise", 0, False),
        ("enterprise", 1, True),
        ("enterprise", 120, True),
        ("enterprise", 250, True),
        ("enterprise", 251, False),
        ("starter", 50, False),
        ("ENTERPRISE", 50, False),
        ("", 50, False),
    ]
    mismatches = []
    for tier, credit, expected in cases:
        req = {
            "principal": PRINCIPAL,
            "action": 'AgentCore::Action::"SolariBillingTools___apply_service_credit"',
            "resource": f'AgentCore::Gateway::"{PLACEHOLDER_GW}"',
            "context": {"input": {"tenant_tier": tier, "credit_usd": credit}},
        }
        cfn_ok = cedarpy.is_authorized(req, cedar_src, "[]").allowed
        py_ok = evaluate_cedar_credit_policy(tier, credit)["decision"] == "ALLOW"
        if not (cfn_ok == py_ok == expected):
            mismatches.append({"tier": tier, "credit": credit, "expected": expected, "cfn": cfn_ok, "python": py_ok})
    return {
        "lab": "agentcore-gateway-traffic-governance",
        "verified": not mismatches,
        "cases_checked": len(cases),
        "mismatches": mismatches,
    }


def _run_script_proof(slug: str) -> dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, str(LABS_DIR / slug / "scripts" / "prove_policy.py")],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0 and proc.stdout.strip().startswith("{"):
        data = json.loads(proc.stdout)
        data.setdefault("lab", slug)
        return data
    return {"lab": slug, "verified": False, "error": (proc.stderr or proc.stdout).strip()[:300]}


def prove_all() -> dict[str, Any]:
    results = [
        _run_script_proof("agentcore-member-services"),
        _run_script_proof("agentcore"),
        prove_strands_lakehouse(),
        prove_regulated_claims_copilot(),
        prove_gateway_traffic_governance(),
    ]
    all_ok = all(r.get("verified") is True for r in results)
    total_cases = sum(int(r.get("cases_checked", 0)) for r in results)
    return {
        "cedar_labs_proved": len(results),
        "total_boundary_cases": total_cases,
        "all_verified": all_ok,
        "results": results,
    }


def main() -> int:
    summary = prove_all()
    print(json.dumps(summary, indent=2))
    return 0 if summary["all_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
