#!/usr/bin/env python3
"""Zero-drift CloudFormation resource dependency graph extractor ($0.00 AWS spend).

Parses any lab's infra/template.yaml (!Ref, !GetAtt, !Sub, DependsOn) and
cross-references pricing/us-west-2.json to emit a structured node/edge graph
plus an adaptive Light/Dark SVG topology for the Studio Workbench.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.policy_gate import load_pricing_catalog, parse_cfn_yaml

SUB_VAR_RE = re.compile(r"\$\{([A-Za-z0-9]+)(?:\.[A-Za-z0-9]+)?\}")


def _extract_refs(obj: Any, resource_ids: set[str], out: set[tuple[str, str]]) -> None:
    """Recursively collect (target_logical_id, edge_kind) references from CFN properties."""
    if isinstance(obj, dict):
        if "!Ref" in obj and isinstance(obj["!Ref"], str) and obj["!Ref"] in resource_ids:
            out.add((obj["!Ref"], "Ref"))
        if "!GetAtt" in obj:
            ga = obj["!GetAtt"]
            target = ga.split(".", 1)[0] if isinstance(ga, str) else (ga[0] if isinstance(ga, list) and ga else "")
            if isinstance(target, str) and target in resource_ids:
                out.add((target, "GetAtt"))
        if "!Sub" in obj:
            sub = obj["!Sub"]
            tmpl = sub[0] if isinstance(sub, list) and sub else (sub if isinstance(sub, str) else "")
            if isinstance(tmpl, str):
                for m in SUB_VAR_RE.findall(tmpl):
                    if m in resource_ids:
                        out.add((m, "Sub"))
            if isinstance(sub, list) and len(sub) > 1:
                _extract_refs(sub[1], resource_ids, out)
        for k, v in obj.items():
            if k not in {"!Ref", "!GetAtt", "!Sub"}:
                _extract_refs(v, resource_ids, out)
    elif isinstance(obj, list):
        for item in obj:
            _extract_refs(item, resource_ids, out)


def _category_for_type(rtype: str) -> str:
    if rtype.startswith(("AWS::BedrockAgentCore::", "AWS::Bedrock::")):
        return "ai_control"
    if rtype.startswith(("AWS::S3Vectors::", "AWS::S3Tables::", "AWS::DSQL::", "AWS::DynamoDB::", "AWS::S3::", "AWS::CleanRooms::", "AWS::Athena::", "AWS::Glue::")):
        return "data_plane"
    if rtype.startswith(("AWS::IAM::", "AWS::Cognito::", "AWS::Lambda::Permission")):
        return "security_iam"
    return "compute_ops"


def build_cfn_graph(template_path: Path) -> dict[str, Any]:
    parsed = parse_cfn_yaml(template_path.read_text(encoding="utf-8"))
    catalog = load_pricing_catalog()
    billable_map = catalog.get("resource_cost_catalog", {})
    resources = parsed.get("Resources") or {}
    resource_ids = {k for k, v in resources.items() if isinstance(v, dict)}

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []

    for logical_id in sorted(resource_ids):
        res = resources[logical_id]
        rtype = str(res.get("Type", ""))
        cost_entry = billable_map.get(rtype)
        nodes.append(
            {
                "id": logical_id,
                "type": rtype,
                "category": _category_for_type(rtype),
                "billable": cost_entry is not None,
                "service": cost_entry["service"] if cost_entry else rtype.split("::")[1] if "::" in rtype else rtype,
                "unit": cost_entry["unit"] if cost_entry else "Zero control-plane cost",
            }
        )
        found: set[tuple[str, str]] = set()
        dep = res.get("DependsOn")
        if isinstance(dep, str) and dep in resource_ids:
            found.add((dep, "DependsOn"))
        elif isinstance(dep, list):
            for d in dep:
                if isinstance(d, str) and d in resource_ids:
                    found.add((d, "DependsOn"))
        _extract_refs(res.get("Properties") or {}, resource_ids, found)
        for target, kind in sorted(found):
            if target != logical_id:
                edges.append({"source": logical_id, "target": target, "kind": kind})

    return {
        "template": str(template_path.relative_to(REPO_ROOT)) if template_path.is_relative_to(REPO_ROOT) else str(template_path),
        "node_count": len(nodes),
        "edge_count": len(edges),
        "billable_node_count": sum(1 for n in nodes if n["billable"]),
        "nodes": nodes,
        "edges": edges,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract zero-drift CloudFormation dependency graph")
    parser.add_argument("lab", help="Lab slug under labs/ (e.g. regulated-claims-copilot)")
    args = parser.parse_args()
    tpl = REPO_ROOT / "labs" / args.lab / "infra" / "template.yaml"
    if not tpl.exists():
        print(json.dumps({"error": f"Template not found: {tpl}"}))
        return 1
    print(json.dumps(build_cfn_graph(tpl), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
