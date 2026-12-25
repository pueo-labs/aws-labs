#!/usr/bin/env python3
"""First-Try CloudFormation Deployability Auditor across all 20 labs and 3 modules ($0 AWS spend).

Catches real-world AWS CloudFormation CREATE_FAILED / DELETE_FAILED traps beyond cfn-lint:
1. Parameter Defaults strictly match AllowedPattern & AllowedValues.
2. Every !Sub ${Var} resolves to a Parameter, Resource, Resource.Attr, AWS::* pseudo-param, or mapping key.
3. Bedrock KnowledgeBase IAM RoleName begins with AmazonBedrockExecutionRoleForKnowledgeBase_.
4. Bedrock DataSource sets DataDeletionPolicy: DELETE for clean sandbox teardown.
5. AgentCore OnlineEvaluationConfig uses !GetAtt EvaluatorId (never !Ref ARN).
6. AgentCore GatewayRateLimit Entries[*].Dimensions keys match DimensionKeys exactly.
7. Aurora DSQL Cluster sets DeletionProtectionEnabled: false.
8. Kinesis Data Streams use ON_DEMAND mode and KMS StreamEncryption.
9. Every inline AgentCore Cedar Policy parses cleanly in cedarpy.
10. No IAM/ResourcePolicy uses the non-existent s3tables:PutRows action (must be s3tables:PutTableData).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import cedarpy
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
LABS_DIR = REPO_ROOT / "labs"
MODULES_DIR = REPO_ROOT / "modules"

PSEUDO_PARAMS = {
    "AWS::AccountId",
    "AWS::NotificationARNs",
    "AWS::NoValue",
    "AWS::Partition",
    "AWS::Region",
    "AWS::StackId",
    "AWS::StackName",
    "AWS::URLSuffix",
}
SUB_VAR_RE = re.compile(r"\$\{([!A-Za-z0-9_.:-]+)\}")
PLACEHOLDER_GW = "arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/gw-DeployCheck01"


class _Loader(yaml.SafeLoader):
    pass


for _tag in ("!Ref", "!Sub", "!GetAtt", "!Join", "!Select", "!Split", "!FindInMap", "!If", "!Not", "!Equals", "!And", "!Or", "!Condition", "!ImportValue", "!Base64"):
    _Loader.add_constructor(
        _tag,
        lambda loader, node, t=_tag: {
            t: loader.construct_scalar(node)
            if isinstance(node, yaml.ScalarNode)
            else (loader.construct_sequence(node) if isinstance(node, yaml.SequenceNode) else loader.construct_mapping(node))
        },
    )


def _walk_sub_strings(obj: Any, found: list[tuple[str, set[str]]]) -> None:
    if isinstance(obj, dict):
        if "!Sub" in obj:
            val = obj["!Sub"]
            if isinstance(val, str):
                found.append((val, set()))
            elif isinstance(val, list) and len(val) == 2 and isinstance(val[0], str) and isinstance(val[1], dict):
                found.append((val[0], set(val[1].keys())))
                _walk_sub_strings(val[1], found)
        else:
            for v in obj.values():
                _walk_sub_strings(v, found)
    elif isinstance(obj, list):
        for item in obj:
            _walk_sub_strings(item, found)


def _walk_strings(obj: Any) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(_walk_strings(v))
    elif isinstance(obj, list):
        for item in obj:
            out.extend(_walk_strings(item))
    return out


def audit_template(template_path: Path) -> list[dict[str, str]]:
    doc = yaml.load(template_path.read_text(encoding="utf-8"), Loader=_Loader) or {}
    rel = str(template_path.relative_to(REPO_ROOT)) if template_path.is_relative_to(REPO_ROOT) else str(template_path)
    params = doc.get("Parameters") or {}
    resources = doc.get("Resources") or {}
    findings: list[dict[str, str]] = []

    def fail(check: str, resource: str, msg: str) -> None:
        findings.append({"template": rel, "check": check, "resource": resource, "message": msg})

    # 1. Parameter Defaults match AllowedPattern & AllowedValues
    for pname, pspec in params.items():
        if not isinstance(pspec, dict) or "Default" not in pspec:
            continue
        default_val = pspec["Default"]
        if "AllowedValues" in pspec and default_val not in pspec["AllowedValues"]:
            fail("PARAM_DEFAULT_ALLOWED_VALUE", pname, f"Default {default_val!r} not in AllowedValues {pspec['AllowedValues']!r}")
        if "AllowedPattern" in pspec and not re.match(str(pspec["AllowedPattern"]), str(default_val)):
            fail("PARAM_DEFAULT_PATTERN", pname, f"Default {default_val!r} does not match AllowedPattern {pspec['AllowedPattern']!r}")

    # 2. All !Sub ${Var} variables resolve cleanly
    known_symbols = set(params.keys()) | set(resources.keys()) | PSEUDO_PARAMS
    subs: list[tuple[str, set[str]]] = []
    _walk_sub_strings(doc, subs)
    for sub_str, local_vars in subs:
        for var in SUB_VAR_RE.findall(sub_str):
            if var.startswith("!"):
                continue  # Escaped literal ${!foo}
            base = var.split(".", 1)[0]
            if var not in PSEUDO_PARAMS and var not in local_vars and base not in known_symbols:
                fail("SUB_UNRESOLVED_VARIABLE", var, f"Unresolved !Sub variable '${{{var}}}'")

    # 3-10. Service-specific first-try deployability invariants
    for rid, res in resources.items():
        if not isinstance(res, dict):
            continue
        rtype = str(res.get("Type", ""))
        props = res.get("Properties") or {}

        if rtype == "AWS::Bedrock::KnowledgeBase":
            role_ref = props.get("RoleArn")
            role_id = None
            if isinstance(role_ref, dict) and "!GetAtt" in role_ref:
                ga = role_ref["!GetAtt"]
                role_id = ga.split(".")[0] if isinstance(ga, str) else (ga[0] if isinstance(ga, list) and ga else None)
            if role_id and role_id in resources:
                rname = (resources[role_id].get("Properties") or {}).get("RoleName")
                rname_str = rname["!Sub"] if isinstance(rname, dict) and "!Sub" in rname else str(rname or "")
                if not str(rname_str).startswith("AmazonBedrockExecutionRoleForKnowledgeBase_"):
                    fail("BEDROCK_KB_ROLE_PREFIX", rid, f"KB role '{role_id}' RoleName must start with 'AmazonBedrockExecutionRoleForKnowledgeBase_'")

        if rtype == "AWS::Bedrock::DataSource":
            if props.get("DataDeletionPolicy") != "DELETE":
                fail("BEDROCK_DS_CLEAN_TEARDOWN", rid, "AWS::Bedrock::DataSource must set DataDeletionPolicy: DELETE for clean sandbox teardown")

        if rtype == "AWS::BedrockAgentCore::OnlineEvaluationConfig":
            for ev in props.get("Evaluators") or []:
                ev_id = ev.get("EvaluatorId") if isinstance(ev, dict) else None
                if isinstance(ev_id, dict) and "!Ref" in ev_id:
                    fail("ONLINE_EVAL_REF_VS_GETATT", rid, "OnlineEvaluationConfig EvaluatorId must use !GetAtt Evaluator.EvaluatorId (not !Ref which returns ARN)")

        if rtype == "AWS::BedrockAgentCore::GatewayRateLimit":
            dim_keys = set(props.get("DimensionKeys") or [])
            for idx, entry in enumerate(props.get("Entries") or []):
                entry_dims = set((entry.get("Dimensions") or {}).keys())
                if entry_dims != dim_keys:
                    fail("RATE_LIMIT_DIMENSION_MISMATCH", rid, f"Entries[{idx}].Dimensions keys {sorted(entry_dims)} != DimensionKeys {sorted(dim_keys)}")

        if rtype == "AWS::DSQL::Cluster":
            if props.get("DeletionProtectionEnabled") is not False:
                fail("DSQL_DELETION_PROTECTION", rid, "Sandbox AWS::DSQL::Cluster must set DeletionProtectionEnabled: false")

        if rtype == "AWS::Kinesis::Stream":
            mode = (props.get("StreamModeDetails") or {}).get("StreamMode")
            if mode != "ON_DEMAND":
                fail("KINESIS_ON_DEMAND_REQUIRED", rid, f"Kinesis stream must use ON_DEMAND mode, found {mode!r}")
            if not props.get("StreamEncryption"):
                fail("KINESIS_ENCRYPTION_REQUIRED", rid, "Kinesis stream must enable StreamEncryption (KMS)")

        if rtype == "AWS::BedrockAgentCore::Policy":
            raw = ((props.get("Definition") or {}).get("Cedar") or {}).get("Statement")
            if isinstance(raw, dict) and "!Sub" in raw:
                sub = raw["!Sub"]
                raw = sub[0] if isinstance(sub, list) else sub
            if isinstance(raw, str):
                stmt = raw.replace("${GatewayArn}", PLACEHOLDER_GW)
                try:
                    cedarpy.is_authorized(
                        {
                            "principal": 'AgentCore::IamEntity::"arn:aws:iam::123456789012:role/test"',
                            "action": 'AgentCore::Action::"Test___noop"',
                            "resource": f'AgentCore::Gateway::"{PLACEHOLDER_GW}"',
                            "context": {"input": {}},
                        },
                        stmt,
                        "[]",
                    )
                except Exception as exc:  # noqa: BLE001
                    fail("CEDAR_INLINE_SYNTAX", rid, f"Inline Cedar statement failed cedarpy parse: {exc}")

        if rtype in {"AWS::IAM::Role", "AWS::S3Tables::TableBucketPolicy", "AWS::S3Tables::TablePolicy"}:
            if "s3tables:PutRows" in _walk_strings(props):
                fail("INVALID_S3TABLES_IAM_ACTION", rid, "Use valid IAM action 's3tables:PutTableData' instead of non-existent 's3tables:PutRows'")

    return findings


def audit_all_templates() -> dict[str, Any]:
    templates = sorted(LABS_DIR.glob("*/infra/template.yaml")) + sorted(MODULES_DIR.glob("*/template.yaml"))
    all_findings: list[dict[str, str]] = []
    for tpl in templates:
        all_findings.extend(audit_template(tpl))
    return {
        "auditor": "cfn-first-try-deployability",
        "templates_checked": len(templates),
        "finding_count": len(all_findings),
        "passed": len(all_findings) == 0,
        "findings": all_findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit all CloudFormation templates for first-try deployability ($0 AWS spend)")
    parser.add_argument("--template", default=None, help="Optional single template path")
    args = parser.parse_args()
    if args.template:
        f = audit_template(Path(args.template))
        report = {"templates_checked": 1, "finding_count": len(f), "passed": len(f) == 0, "findings": f}
    else:
        report = audit_all_templates()
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
