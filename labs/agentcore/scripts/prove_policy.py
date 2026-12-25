#!/usr/bin/env python3
"""Offline Cedar policy equivalence proof for labs/agentcore (#1, #8, #9)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import cedarpy
import yaml

LAB_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = LAB_ROOT.parent.parent
for p in (str(REPO_ROOT), str(LAB_ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

from desk_engine import DeskEngine  # type: ignore[import-not-found]

TEMPLATE_PATH = LAB_ROOT / "infra" / "template.yaml"
SPEC_PATH = LAB_ROOT / "infra" / "cedar" / "spec.cedar"
PLACEHOLDER_GW = "arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/eqdesk-gw-Spec01"
PRINCIPAL = 'AgentCore::IamEntity::"arn:aws:iam::123456789012:role/eqdesk-caller-Spec01"'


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


def extract_cfn_cedar_policies(template_text: str) -> str:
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


TEST_CASES: list[tuple[str, dict[str, Any], bool]] = [
    ("lookup_equipment_inventory", {"item_id": "REC-204"}, True),
    ("lookup_equipment_inventory", {"item_id": "CAM-900"}, True),
    ("reserve_equipment", {"item_id": "REC-204", "gear_tier": "standard", "crew_id": "CREW-401"}, True),
    ("reserve_equipment", {"item_id": "CAM-900", "gear_tier": "restricted", "crew_id": "CREW-401"}, False),
    ("reserve_equipment", {"item_id": "CAM-900", "gear_tier": "classified", "crew_id": "CREW-401"}, False),
    ("reserve_equipment", {"item_id": "CAM-900", "gear_tier": "", "crew_id": "CREW-401"}, False),
    ("reserve_equipment", {"item_id": "CAM-900", "gear_tier": "STANDARD", "crew_id": "CREW-401"}, False),
    ("delete_equipment", {"item_id": "REC-204", "gear_tier": "standard"}, False),
]


def prove_policy_equivalence(template_text: str | None = None) -> dict[str, Any]:
    tpl_text = template_text if template_text is not None else TEMPLATE_PATH.read_text(encoding="utf-8")
    cfn_cedar = extract_cfn_cedar_policies(tpl_text)
    spec_cedar = SPEC_PATH.read_text(encoding="utf-8")
    desk = DeskEngine.from_fixtures()

    mismatches: list[dict[str, Any]] = []
    if not re.search(r"forbid\s*\(", cfn_cedar):
        mismatches.append({"error": "Template missing explicit Cedar forbid statement"})

    for tool, args, expected in TEST_CASES:
        req = {
            "principal": PRINCIPAL,
            "action": f'AgentCore::Action::"EqDeskTools___{tool}"',
            "resource": f'AgentCore::Gateway::"{PLACEHOLDER_GW}"',
            "context": {"input": args},
        }
        cfn_ok = cedarpy.is_authorized(req, cfn_cedar, "[]").allowed
        spec_ok = cedarpy.is_authorized(req, spec_cedar, "[]").allowed
        py_ok = desk.evaluate_policy(tool, args)
        if not (cfn_ok == spec_ok == py_ok == expected):
            mismatches.append(
                {
                    "tool": tool,
                    "args": args,
                    "expected": expected,
                    "cfn": cfn_ok,
                    "spec": spec_ok,
                    "python": py_ok,
                }
            )

    return {
        "lab": "agentcore",
        "verified": len(mismatches) == 0,
        "cases_checked": len(TEST_CASES),
        "mismatches": mismatches,
    }


def main() -> int:
    result = prove_policy_equivalence()
    print(json.dumps(result, indent=2))
    return 0 if result["verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
