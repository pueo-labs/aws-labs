#!/usr/bin/env python3
"""Policy-as-Code Security, IAM Least-Privilege, WAF Pilot-Readiness, FinOps & Cost-Model Gate.

Enforces 14 deterministic AWS Well-Architected rules matching policies/aws_labs.guard,
verifies every billable AWS::* CloudFormation resource is modeled in plan.py using
pricing/us-west-2.json, and can emit industry-standard SARIF 2.1.0 security reports
for GitHub Code Scanning / enterprise DevSecOps pipelines ($0.00 AWS spend).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
LABS_DIR = REPO_ROOT / "labs"
MODULES_DIR = REPO_ROOT / "modules"
PRICING_CATALOG_PATH = REPO_ROOT / "pricing" / "us-west-2.json"
GUARD_POLICY_PATH = REPO_ROOT / "policies" / "aws_labs.guard"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")

FORBIDDEN_MANAGED_POLICIES = (
    "AdministratorAccess",
    "PowerUserAccess",
    "IAMFullAccess",
)

CFN_TAGS = [
    "!Ref",
    "!Sub",
    "!GetAtt",
    "!Join",
    "!Select",
    "!Split",
    "!FindInMap",
    "!If",
    "!Not",
    "!Equals",
    "!And",
    "!Or",
    "!Condition",
    "!ImportValue",
    "!Cidr",
    "!Base64",
    "!GetAZs",
]


class _CfnSafeLoader(yaml.SafeLoader):
    pass


def _make_tag_constructor(tag: str):
    def _ctor(loader: yaml.Loader, node: yaml.Node) -> dict[str, Any]:
        if isinstance(node, yaml.ScalarNode):
            return {tag: loader.construct_scalar(node)}
        if isinstance(node, yaml.SequenceNode):
            return {tag: loader.construct_sequence(node)}
        if isinstance(node, yaml.MappingNode):
            return {tag: loader.construct_mapping(node)}
        return {tag: None}

    return _ctor


for _t in CFN_TAGS:
    _CfnSafeLoader.add_constructor(_t, _make_tag_constructor(_t))


def parse_cfn_yaml(text: str) -> dict[str, Any]:
    data = yaml.load(text, Loader=_CfnSafeLoader)
    if not isinstance(data, dict):
        return {}
    return data


def load_pricing_catalog(path: Path = PRICING_CATALOG_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _as_list(val: Any) -> list[Any]:
    if val is None:
        return []
    return val if isinstance(val, list) else [val]


def _is_wildcard(val: Any) -> bool:
    if isinstance(val, str):
        return val.strip() in {"*", "*:*"}
    if isinstance(val, list):
        return any(_is_wildcard(item) for item in val)
    return False


def _has_root_principal(principal: Any) -> bool:
    if isinstance(principal, str):
        return ":root" in principal or principal.strip() == "*"
    if isinstance(principal, list):
        return any(_has_root_principal(item) for item in principal)
    if isinstance(principal, dict):
        return any(_has_root_principal(v) for v in principal.values())
    return False


def _resolve_param_default(value: Any, params: dict[str, Any]) -> Any:
    if isinstance(value, dict) and "!Ref" in value:
        ref_name = value["!Ref"]
        if isinstance(ref_name, str) and ref_name in params:
            return params[ref_name].get("Default", value)
    return value


def _bucket_policy_enforces_tls(bucket_logical_id: str, resources: dict[str, Any]) -> bool:
    """Return True if an AWS::S3::BucketPolicy targets bucket_logical_id and denies aws:SecureTransport == false."""
    for res in resources.values():
        if not isinstance(res, dict) or res.get("Type") != "AWS::S3::BucketPolicy":
            continue
        props = res.get("Properties") or {}
        bref = props.get("Bucket")
        matches_bucket = (
            (isinstance(bref, dict) and bref.get("!Ref") == bucket_logical_id)
            or bref == bucket_logical_id
        )
        if not matches_bucket:
            continue
        doc = props.get("PolicyDocument") or {}
        for stmt in _as_list(doc.get("Statement")):
            if not isinstance(stmt, dict) or stmt.get("Effect") != "Deny":
                continue
            cond = stmt.get("Condition") or {}
            bool_cond = cond.get("Bool") or {}
            sec = bool_cond.get("aws:SecureTransport")
            if sec is False or str(sec).lower() == "false":
                return True
    return False


def evaluate_template_rules(
    template: dict[str, Any],
    *,
    source_name: str,
    catalog: dict[str, Any] | None = None,
    plan_price_card: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Run all 14 Policy-as-Code & WAF pilot-readiness rules against a parsed CloudFormation template."""
    cat = catalog or load_pricing_catalog()
    findings: list[dict[str, str]] = []
    resources = template.get("Resources") or {}
    params = template.get("Parameters") or {}

    def fail(rule: str, resource: str, message: str) -> None:
        findings.append({"rule": rule, "source": source_name, "resource": resource, "message": message})

    forbidden_types = set(cat.get("forbidden_idle_burn_types", []))
    billable_catalog = cat.get("resource_cost_catalog", {})
    zero_cost_types = set(cat.get("control_plane_zero_cost_types", []))

    for logical_id, res in resources.items():
        if not isinstance(res, dict):
            continue
        rtype = str(res.get("Type", ""))
        props = res.get("Properties") or {}

        # Rule 3: FINOPS_NO_NAT_GATEWAY (and other forbidden idle-burn resources)
        if rtype == "AWS::EC2::NatGateway":
            fail("FINOPS_NO_NAT_GATEWAY", logical_id, "NAT Gateway (~$32/mo idle) is forbidden in sandbox labs.")
        elif rtype == "AWS::BedrockAgentCore::Memory":
            fail("SEC_AGENTCORE_MEMORY_DISABLED", logical_id, "Managed AgentCore Memory must remain disabled by default.")
        elif rtype in forbidden_types:
            fail("FINOPS_NO_NAT_GATEWAY", logical_id, f"Forbidden always-on/idle-burn resource type '{rtype}'.")

        # Rules 1 & 2: IAM_NO_ADMIN_WILDCARD and IAM_NO_ROOT_TRUST (inline + ManagedPolicyArns)
        if rtype == "AWS::IAM::Role":
            trust_doc = props.get("AssumeRolePolicyDocument") or {}
            for stmt in _as_list(trust_doc.get("Statement")):
                if isinstance(stmt, dict) and stmt.get("Effect") == "Allow":
                    if _has_root_principal(stmt.get("Principal")):
                        fail("IAM_NO_ROOT_TRUST", logical_id, "AssumeRolePolicyDocument must not trust account :root or '*' principal.")
            for m_arn in _as_list(props.get("ManagedPolicyArns")):
                arn_str = json.dumps(m_arn) if isinstance(m_arn, dict) else str(m_arn)
                if any(bad in arn_str for bad in FORBIDDEN_MANAGED_POLICIES):
                    fail("IAM_NO_ADMIN_WILDCARD", logical_id, f"IAM Role attaches overly broad managed policy '{arn_str}'.")
            for pol in _as_list(props.get("Policies")):
                if not isinstance(pol, dict):
                    continue
                doc = pol.get("PolicyDocument") or {}
                for stmt in _as_list(doc.get("Statement")):
                    if not isinstance(stmt, dict) or stmt.get("Effect") != "Allow":
                        continue
                    actions = _as_list(stmt.get("Action"))
                    resources_list = _as_list(stmt.get("Resource"))
                    if any(_is_wildcard(a) for a in actions):
                        fail("IAM_NO_ADMIN_WILDCARD", logical_id, "Inline IAM policy grants wildcard Action '*' or '*:*'.")
                    elif any(isinstance(a, str) and a.endswith(":*") for a in actions) and any(_is_wildcard(r) for r in resources_list):
                        fail(
                            "IAM_NO_ADMIN_WILDCARD",
                            logical_id,
                            f"Inline IAM policy grants service wildcard {actions} on Resource '*'.",
                        )

        # Rule 4: FINOPS_NO_PROVISIONED_DDB
        if rtype == "AWS::DynamoDB::Table":
            if props.get("BillingMode") != "PAY_PER_REQUEST":
                fail("FINOPS_NO_PROVISIONED_DDB", logical_id, "DynamoDB table must specify BillingMode: PAY_PER_REQUEST.")
            if "ProvisionedThroughput" in props:
                fail("FINOPS_NO_PROVISIONED_DDB", logical_id, "DynamoDB table must not declare ProvisionedThroughput.")

        # Rule 5: FINOPS_LOG_RETENTION_BOUNDED
        if rtype == "AWS::Logs::LogGroup":
            ret = _resolve_param_default(props.get("RetentionInDays"), params)
            if not isinstance(ret, int) or ret <= 0 or ret > 7:
                fail("FINOPS_LOG_RETENTION_BOUNDED", logical_id, f"LogGroup RetentionInDays must be an integer <= 7 (got {ret!r}).")

        # Rule 6 & Rule 13: SEC_S3_PRIVATE_AND_ENCRYPTED + SEC_S3_TLS_ONLY_BUCKET_POLICY
        if rtype == "AWS::S3::Bucket":
            if not props.get("BucketEncryption"):
                fail("SEC_S3_PRIVATE_AND_ENCRYPTED", logical_id, "S3 bucket must configure BucketEncryption.")
            pab = props.get("PublicAccessBlockConfiguration") or {}
            req_pab = ["BlockPublicAcls", "BlockPublicPolicy", "IgnorePublicAcls", "RestrictPublicBuckets"]
            missing_pab = [k for k in req_pab if pab.get(k) is not True]
            if missing_pab:
                fail(
                    "SEC_S3_PRIVATE_AND_ENCRYPTED",
                    logical_id,
                    f"S3 bucket PublicAccessBlockConfiguration missing true flags: {missing_pab}.",
                )
            if not props.get("LifecycleConfiguration"):
                fail("SEC_S3_PRIVATE_AND_ENCRYPTED", logical_id, "S3 bucket must set LifecycleConfiguration to auto-expire sandbox objects.")
            if not _bucket_policy_enforces_tls(logical_id, resources):
                fail(
                    "SEC_S3_TLS_ONLY_BUCKET_POLICY",
                    logical_id,
                    f"S3 bucket '{logical_id}' must attach an AWS::S3::BucketPolicy denying aws:SecureTransport == false.",
                )

        # Rule 7: SEC_COGNITO_ADMIN_CREATE_AND_LITE
        if rtype == "AWS::Cognito::UserPool":
            if props.get("UserPoolTier") != "LITE":
                fail("SEC_COGNITO_ADMIN_CREATE_AND_LITE", logical_id, f"Cognito UserPool must set UserPoolTier: LITE (got {props.get('UserPoolTier')!r}).")
            admin_cfg = props.get("AdminCreateUserConfig") or {}
            if admin_cfg.get("AllowAdminCreateUserOnly") is not True:
                fail("SEC_COGNITO_ADMIN_CREATE_AND_LITE", logical_id, "Cognito UserPool must set AdminCreateUserConfig.AllowAdminCreateUserOnly: true.")

        # Rule 8: SEC_AGENTCORE_MEMORY_DISABLED
        if rtype == "AWS::BedrockAgentCore::Harness":
            if props.get("MemoryConfiguration") or props.get("MemoryId"):
                fail("SEC_AGENTCORE_MEMORY_DISABLED", logical_id, "AgentCore Harness must not enable managed Memory by default.")
            tool_cfg = props.get("ToolConfiguration") or {}
            allowed_tools = tool_cfg.get("AllowedTools")
            if isinstance(allowed_tools, list) and any(t == "*" for t in allowed_tools):
                fail("SEC_AGENTCORE_MEMORY_DISABLED", logical_id, "AgentCore Harness AllowedTools must not include wildcard '*'.")

        # Rule 9: SEC_DSQL_DELETION_UNPROTECTED_SANDBOX
        if rtype == "AWS::DSQL::Cluster":
            dp = _resolve_param_default(props.get("DeletionProtectionEnabled"), params)
            if dp is not False:
                fail(
                    "SEC_DSQL_DELETION_UNPROTECTED_SANDBOX",
                    logical_id,
                    f"Aurora DSQL sandbox cluster must set DeletionProtectionEnabled: false (got {dp!r}).",
                )

        # Rule 10: SEC_CODE_INTERPRETER_SANDBOX_MODE
        if rtype == "AWS::BedrockAgentCore::CodeInterpreterCustom":
            net = props.get("NetworkConfiguration") or {}
            if net.get("NetworkMode") != "SANDBOX":
                fail(
                    "SEC_CODE_INTERPRETER_SANDBOX_MODE",
                    logical_id,
                    f"CodeInterpreterCustom must use NetworkMode: SANDBOX (got {net.get('NetworkMode')!r}).",
                )

        # Rule 11: FINOPS_ATHENA_BYTES_CUTOFF
        if rtype == "AWS::Athena::WorkGroup":
            wg_cfg = props.get("WorkGroupConfiguration") or {}
            cutoff = _resolve_param_default(wg_cfg.get("BytesScannedCutoffPerQuery"), params)
            if not isinstance(cutoff, int) or cutoff <= 0 or cutoff > 104_857_600:
                fail(
                    "FINOPS_ATHENA_BYTES_CUTOFF",
                    logical_id,
                    f"Athena WorkGroup BytesScannedCutoffPerQuery must be <= 104857600 bytes (100 MB), got {cutoff!r}.",
                )

        # Rule 14: OPS_LAMBDA_JSON_LOGGING_AND_TRACING (WAF Operational Excellence, $0 idle cost)
        if rtype == "AWS::Lambda::Function":
            log_cfg = props.get("LoggingConfig") or {}
            trace_cfg = props.get("TracingConfig") or {}
            if log_cfg.get("LogFormat") != "JSON":
                fail(
                    "OPS_LAMBDA_JSON_LOGGING_AND_TRACING",
                    logical_id,
                    "Lambda function must enable LoggingConfig.LogFormat: JSON for structured observability.",
                )
            if trace_cfg.get("Mode") not in {"PassThrough", "Active"}:
                fail(
                    "OPS_LAMBDA_JSON_LOGGING_AND_TRACING",
                    logical_id,
                    "Lambda function must enable TracingConfig.Mode: PassThrough (or Active) for X-Ray trace propagation.",
                )

        # Rule 12: COST_MODEL_RESOURCE_COVERAGE
        if plan_price_card is not None:
            if rtype in billable_catalog:
                entry = billable_catalog[rtype]
                accepted = entry.get("accepted_plan_keys", [])
                single_run = plan_price_card.get("single_run") or {}
                single_run_keys = set(single_run.keys()) if isinstance(single_run, dict) else set()
                matched = any(
                    any(k == acc or k.startswith(acc) for acc in accepted)
                    for k in single_run_keys
                )
                if not matched:
                    fail(
                        "COST_MODEL_RESOURCE_COVERAGE",
                        logical_id,
                        f"Billable resource '{rtype}' ({entry['service']}) is deployed in template but missing from plan.py price_card.single_run (expected one of {accepted}, found {sorted(single_run_keys)}).",
                    )
                excluded_lower = " ".join(str(x).lower() for x in (plan_price_card.get("excluded_by_default") or []))
                if rtype == "AWS::DynamoDB::Table" and "durable database" in excluded_lower:
                    fail(
                        "COST_MODEL_RESOURCE_COVERAGE",
                        logical_id,
                        "Template deploys AWS::DynamoDB::Table, so price_card.excluded_by_default must not claim 'Durable database' is excluded.",
                    )
                if rtype == "AWS::DSQL::Cluster" and "durable database" in excluded_lower:
                    fail(
                        "COST_MODEL_RESOURCE_COVERAGE",
                        logical_id,
                        "Template deploys AWS::DSQL::Cluster, so price_card.excluded_by_default must not claim 'Durable database' is excluded.",
                    )
            elif rtype not in zero_cost_types and rtype not in forbidden_types:
                fail(
                    "COST_MODEL_RESOURCE_COVERAGE",
                    logical_id,
                    f"Resource type '{rtype}' is not registered in pricing/us-west-2.json (add to resource_cost_catalog or control_plane_zero_cost_types).",
                )

    return findings


def to_sarif_210(report: dict[str, Any]) -> dict[str, Any]:
    """Convert policy_gate findings into SARIF 2.1.0 for GitHub Code Scanning / DevSecOps."""
    results = []
    for f in report.get("findings", []):
        src = f["source"]
        uri = f"{src}/infra/template.yaml" if src.startswith("labs/") else f"{src}/template.yaml"
        results.append(
            {
                "ruleId": f["rule"],
                "level": "error",
                "message": {"text": f"[{f['resource']}] {f['message']}"},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": uri},
                        }
                    }
                ],
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "aws-labs-policy-gate",
                        "version": "1.1.0",
                        "informationUri": "https://github.com/pueo-labs/aws-labs",
                    }
                },
                "results": results,
            }
        ],
    }


def _load_lab_price_card(lab_dir: Path) -> dict[str, Any] | None:
    plan_script = lab_dir / "scripts" / "plan.py"
    if not plan_script.exists():
        return None
    proc = subprocess.run(
        [sys.executable, str(plan_script), "--run-id", "PolicyGate01"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return {}
    try:
        return json.loads(proc.stdout).get("price_card") or {}
    except json.JSONDecodeError:
        return {}


def scan_repository(*, lab_slug: str | None = None) -> dict[str, Any]:
    catalog = load_pricing_catalog()
    targets: list[tuple[str, Path, dict[str, Any] | None]] = []

    if lab_slug:
        if not SLUG_RE.match(lab_slug):
            return {"passed": False, "error": f"Invalid lab slug '{lab_slug}'", "findings": []}
        lab_dir = (LABS_DIR / lab_slug).resolve()
        if lab_dir.parent != LABS_DIR.resolve():
            return {"passed": False, "error": f"Invalid lab path '{lab_slug}'", "findings": []}
        tpl = lab_dir / "infra" / "template.yaml"
        if not tpl.exists():
            return {"passed": False, "error": f"Lab template not found: {tpl}", "findings": []}
        targets.append((f"labs/{lab_slug}", tpl, _load_lab_price_card(lab_dir)))
    else:
        for lab_dir in sorted(p for p in LABS_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")):
            tpl = lab_dir / "infra" / "template.yaml"
            if tpl.exists():
                targets.append((f"labs/{lab_dir.name}", tpl, _load_lab_price_card(lab_dir)))
        if MODULES_DIR.exists():
            for mod_dir in sorted(p for p in MODULES_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")):
                tpl = mod_dir / "template.yaml"
                if tpl.exists():
                    targets.append((f"modules/{mod_dir.name}", tpl, None))

    all_findings: list[dict[str, str]] = []
    scanned: list[dict[str, Any]] = []
    for name, tpl_path, price_card in targets:
        parsed = parse_cfn_yaml(tpl_path.read_text(encoding="utf-8"))
        res_count = len(parsed.get("Resources") or {})
        findings = evaluate_template_rules(parsed, source_name=name, catalog=catalog, plan_price_card=price_card)
        all_findings.extend(findings)
        scanned.append(
            {
                "target": name,
                "resource_count": res_count,
                "cost_model_checked": price_card is not None,
                "passed": len(findings) == 0,
                "finding_count": len(findings),
            }
        )

    return {
        "policy_pack": str(GUARD_POLICY_PATH.relative_to(REPO_ROOT)),
        "pricing_catalog": str(PRICING_CATALOG_PATH.relative_to(REPO_ROOT)),
        "pricing_snapshot_date": catalog.get("snapshot_date"),
        "rules_enforced": 14,
        "targets_scanned": len(scanned),
        "passed": len(all_findings) == 0,
        "finding_count": len(all_findings),
        "targets": scanned,
        "findings": all_findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="14-rule WAF Policy-as-Code, FinOps, Cost-Model & SARIF gate")
    parser.add_argument("--lab", default=None, help="Optional single lab slug to scan")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on any finding")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument("--sarif", default=None, help="Optional path to write SARIF 2.1.0 report")
    args = parser.parse_args()

    report = scan_repository(lab_slug=args.lab)
    if args.sarif:
        sarif_path = Path(args.sarif)
        sarif_path.parent.mkdir(parents=True, exist_ok=True)
        sarif_path.write_text(json.dumps(to_sarif_210(report), indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report.get("passed", False) else 1


if __name__ == "__main__":
    raise SystemExit(main())
