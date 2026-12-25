#!/usr/bin/env python3
"""Zero-credential Model Context Protocol (MCP) server over stdio (JSON-RPC 2.0).

Follows awslabs/mcp standards:
- stdout is reserved exclusively for newline-delimited JSON-RPC 2.0 messages.
- All logs route strictly to stderr.
- Exposes live AWS Data & AI research, cfn-lint schema lookup, botocore wire
  shape inspection, policy-as-code security/FinOps scanning, lab validation, and
  scaffolding tools with $0.00 AWS spend.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] aws-labs-mcp: %(message)s",
)
logger = logging.getLogger("aws-labs-mcp")

SERVER_INFO = {
    "name": "aws-labs-research-mcp",
    "version": "1.0.0",
}
PROTOCOL_VERSION = "2024-11-05"

TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "aws_cfn_schema_lookup",
        "description": "Inspect exact CloudFormation resource schemas bundled in cfn-lint (zero AWS credentials). Supply resource_type (e.g. AWS::S3Vectors::Index) or search substring.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "resource_type": {"type": "string", "description": "Exact CloudFormation type name."},
                "search": {"type": "string", "description": "Substring search across resource types."},
                "region": {"type": "string", "default": "us-west-2"},
            },
        },
    },
    {
        "name": "aws_boto3_operation_lookup",
        "description": "Inspect exact botocore wire-level API input/output shapes for any AWS service operation (e.g. service='s3vectors', operation='QueryVectors').",
        "inputSchema": {
            "type": "object",
            "properties": {
                "service": {"type": "string", "description": "Boto3 client service name (e.g. s3vectors, dsql, bedrock-agentcore)."},
                "operation": {"type": "string", "description": "Optional PascalCase operation name; omit to list operations."},
            },
            "required": ["service"],
        },
    },
    {
        "name": "aws_whats_new_data_ai",
        "description": "Fetch and filter recent AWS What's New Data & AI announcements from the public RSS feed (zero AWS credentials).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "default": 15},
                "offline_xml": {"type": "string", "description": "Optional local RSS XML fixture path for offline runs."},
            },
        },
    },
    {
        "name": "aws_policy_and_cost_scan",
        "description": "Run the 12-rule Policy-as-Code Security, IAM Least-Privilege, FinOps, and Template-to-Cost-Model coverage gate across one or all labs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "lab": {"type": "string", "description": "Optional lab slug; omit to scan all labs and modules."},
            },
        },
    },
    {
        "name": "aws_lab_validate_offline",
        "description": "Run a lab's zero-spend offline validation suite and return its structured JSON receipt.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "lab": {"type": "string", "description": "Lab slug under labs/ (e.g. s3-vectors-rag)."},
                "run_id": {"type": "string", "default": "McpVal01"},
            },
            "required": ["lab"],
        },
    },
    {
        "name": "aws_lab_list",
        "description": "List all labs in pueo-labs/aws-labs with versions, industries, evidence tiers, and template SHA-256 digests.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "aws_docs_and_regional_check",
        "description": "Search official AWS Data/AI & Well-Architected docs, inspect botocore API reference docs, or check multi-Region CloudFormation resource availability (zero AWS credentials).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["docs-search", "regional-matrix", "api-ref", "waf-checklist"], "default": "docs-search"},
                "query": {"type": "string", "description": "Search query for docs-search or resource type for regional-matrix or service for api-ref."},
                "operation": {"type": "string", "description": "Optional operation name for api-ref."},
                "pillar": {"type": "string", "description": "Optional WAF pillar for waf-checklist (all, security, reliability, cost_optimization, operational_excellence, performance_efficiency, sustainability)."},
            },
        },
    },
    {
        "name": "aws_waf_tco_advisor",
        "description": "Compare frugal serverless AWS Data & AI architectures against traditional always-on baselines (1k to 10M req/mo) using pricing/us-west-2.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "enum": ["vector_rag", "serverless_sql", "prompt_routing", "iceberg_lakehouse"], "default": "vector_rag"},
                "monthly_requests": {"type": "integer", "default": 100000},
                "corpus_gb": {"type": "number", "default": 10.0},
            },
        },
    },
    {
        "name": "aws_cedar_prove_all",
        "description": "Extract inline CloudFormation Cedar policies across all 4 Cedar-governed labs and prove equivalence via cedarpy in milliseconds.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "aws_radar_diff_and_price_drift",
        "description": "Run cfn-lint flagship Data & AI coverage diff, pricing catalog freshness/drift check, and digest-bound claim integrity audit.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "aws_cfn_dependency_graph",
        "description": "Extract real CloudFormation resource nodes, !Ref/!GetAtt/!Sub/DependsOn edges, and billable service annotations directly from a lab's infra/template.yaml.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "lab": {"type": "string", "description": "Lab slug under labs/ (e.g. regulated-claims-copilot)."},
            },
            "required": ["lab"],
        },
    },
    {
        "name": "aws_redteam_run",
        "description": "Execute the 56-vector Adversarial Red-Team & Chaos Resilience Suite locally ($0 AWS spend) across Cedar policies, SMT guardrails, DP budgets, OCC ledgers, Athena cutoffs, and MCP security guards.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "lab": {"type": "string", "description": "Optional lab slug or 'platform'; omit to run all 56 vectors."},
            },
        },
    },
    {
        "name": "aws_architecture_advisor",
        "description": "Recommend an AWS Data & AI reference blueprint with explicit 'Why Not X?' tradeoffs, contextual add-ons, and monthly TCO estimates from pricing/us-west-2.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "use_case": {
                    "type": "string",
                    "enum": [
                        "regulated_copilot",
                        "rag_vector_search",
                        "lakehouse_iceberg",
                        "agentic_tool_governance",
                        "serverless_ledger_sql",
                        "data_governance_pii",
                        "multi_party_privacy",
                        "document_and_finops_ai",
                    ],
                    "default": "regulated_copilot",
                },
                "monthly_requests": {"type": "integer", "default": 100000},
                "corpus_gb": {"type": "number", "default": 10.0},
                "compliance_strict": {"type": "boolean", "default": True},
                "hitl_hours": {"type": "number", "default": 0.0},
            },
        },
    },
]


def _run_py(script_rel: str, args: list[str]) -> dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / script_rel), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.stdout.strip().startswith(("{", "[")):
        try:
            return {"exit_code": proc.returncode, "data": json.loads(proc.stdout)}
        except json.JSONDecodeError:
            pass
    return {"exit_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


def _boto3_lookup(service: str, operation: str = "") -> dict[str, Any]:
    import boto3

    sess = boto3.Session()
    avail = sess.get_available_services()
    if service not in avail:
        return {"error": f"Unknown botocore service '{service}'", "available_sample": [s for s in avail if service[:3] in s][:10]}
    client = sess.client(service, region_name="us-west-2")
    ops = sorted(client.meta.service_model.operation_names)
    if not operation:
        return {"service": service, "operation_count": len(ops), "operations": ops}
    if operation not in ops:
        matches = [o for o in ops if operation.lower() in o.lower()][:10]
        return {"error": f"Operation '{operation}' not found on '{service}'", "similar": matches}
    model = client.meta.service_model.operation_model(operation)
    in_shape = model.input_shape
    out_shape = model.output_shape
    return {
        "service": service,
        "operation": operation,
        "input_required": list(in_shape.required_members) if in_shape else [],
        "input_members": {
            k: {"type": v.type_name, "min": v.metadata.get("min"), "max": v.metadata.get("max")}
            for k, v in (in_shape.members.items() if in_shape else [])
        },
        "output_members": {k: v.type_name for k, v in (out_shape.members.items() if out_shape else [])},
    }


def dispatch_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "aws_cfn_schema_lookup":
        args = ["cfn-schema", "--region", str(arguments.get("region", "us-west-2"))]
        if arguments.get("search"):
            args.extend(["--search", str(arguments["search"])])
        elif arguments.get("resource_type"):
            args.append(str(arguments["resource_type"]))
        return _run_py("tools/aws_research.py", args)

    if name == "aws_boto3_operation_lookup":
        return _boto3_lookup(str(arguments["service"]), str(arguments.get("operation", "")))

    if name == "aws_whats_new_data_ai":
        args = ["whats-new", "--topic", "data-ai", "--limit", str(int(arguments.get("limit", 15)))]
        if arguments.get("offline_xml"):
            xml_path = (REPO_ROOT / str(arguments["offline_xml"])).resolve()
            if not str(xml_path).startswith(str(REPO_ROOT.resolve()) + "/") or not xml_path.is_file():
                return {"error": "offline_xml must resolve to an existing file inside the repository"}
            args.extend(["--offline-xml", str(xml_path)])
        return _run_py("tools/aws_research.py", args)

    if name == "aws_policy_and_cost_scan":
        args = ["--json"]
        if arguments.get("lab"):
            slug = str(arguments["lab"])
            if not SLUG_RE.match(slug):
                return {"error": f"Invalid lab slug '{slug}'"}
            args.extend(["--lab", slug])
        return _run_py("tools/policy_gate.py", args)

    if name == "aws_lab_validate_offline":
        slug = str(arguments["lab"])
        if not SLUG_RE.match(slug):
            return {"error": f"Invalid lab slug '{slug}'"}
        run_id = str(arguments.get("run_id", "McpVal01"))
        if not re.match(r"^[A-Za-z][A-Za-z0-9]{2,23}$", run_id):
            return {"error": f"Invalid run_id '{run_id}'"}
        script = (REPO_ROOT / "labs" / slug / "scripts" / "validate.py").resolve()
        if script.parent.parent.parent != (REPO_ROOT / "labs").resolve() or not script.exists():
            return {"error": f"Lab '{slug}' not found"}
        return _run_py(f"labs/{slug}/scripts/validate.py", ["--run-id", run_id, "--offline"])

    if name == "aws_lab_list":
        return _run_py("tools/lab_ctl.py", ["list"])

    if name == "aws_docs_and_regional_check":
        action = str(arguments.get("action") or "docs-search")
        if action == "docs-search":
            args = ["docs-search"]
            if arguments.get("query"):
                args.append(str(arguments["query"]))
            return _run_py("tools/aws_docs.py", args)
        if action == "regional-matrix":
            rtype = str(arguments.get("query") or "AWS::S3Vectors::Index")
            return _run_py("tools/aws_docs.py", ["regional-matrix", rtype])
        if action == "api-ref":
            svc = str(arguments.get("query") or "s3tables")
            args = ["api-ref", svc]
            if arguments.get("operation"):
                args.append(str(arguments["operation"]))
            return _run_py("tools/aws_docs.py", args)
        if action == "waf-checklist":
            pillar = str(arguments.get("pillar") or "all")
            return _run_py("tools/aws_docs.py", ["waf-checklist", "--pillar", pillar])
        return {"error": f"Unknown aws_docs action '{action}'"}

    if name == "aws_waf_tco_advisor":
        from tools.lab_ctl import compute_tco_comparison

        return compute_tco_comparison(
            pattern=str(arguments.get("pattern") or "vector_rag"),
            monthly_requests=int(arguments.get("monthly_requests") or 100_000),
            corpus_gb=float(arguments.get("corpus_gb") or 10.0),
        )

    if name == "aws_cedar_prove_all":
        return _run_py("tools/prove_all_cedar.py", [])

    if name == "aws_radar_diff_and_price_drift":
        return {
            "radar_diff": _run_py("tools/aws_research.py", ["radar-diff"]),
            "price_drift": _run_py("tools/aws_research.py", ["price-drift"]),
            "claim_audit": _run_py("tools/aws_research.py", ["claim-audit"]),
        }

    if name == "aws_cfn_dependency_graph":
        slug = str(arguments.get("lab") or "")
        if not SLUG_RE.match(slug):
            return {"error": f"Invalid lab slug '{slug}'"}
        tpl = (REPO_ROOT / "labs" / slug / "infra" / "template.yaml").resolve()
        if tpl.parent.parent.parent != (REPO_ROOT / "labs").resolve() or not tpl.exists():
            return {"error": f"Lab template for '{slug}' not found"}
        from tools.cfn_graph import build_cfn_graph

        return build_cfn_graph(tpl)

    if name == "aws_redteam_run":
        from tools.redteam_suite import run_redteam_suite

        lab_filter = arguments.get("lab")
        if lab_filter is not None:
            lf = str(lab_filter)
            if lf != "platform" and (not SLUG_RE.match(lf) or not (REPO_ROOT / "labs" / lf).is_dir()):
                return {"error": f"Invalid lab filter '{lf}'"}
            return run_redteam_suite(lab_filter=lf)
        return run_redteam_suite()

    if name == "aws_architecture_advisor":
        from tools.architecture_advisor import advise_architecture

        return advise_architecture(
            use_case=str(arguments.get("use_case") or "regulated_copilot"),
            monthly_requests=int(arguments.get("monthly_requests") or 100_000),
            corpus_gb=float(arguments.get("corpus_gb") or 10.0),
            compliance_strict=bool(arguments.get("compliance_strict", True)),
            hitl_hours=float(arguments.get("hitl_hours") or 0.0),
        )

    return {"error": f"Unknown tool '{name}'"}


def handle_jsonrpc(req: dict[str, Any]) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_SPEC}}
    if method == "tools/call":
        tname = params.get("name", "")
        targs = params.get("arguments") or {}
        try:
            payload = dispatch_tool(tname, targs)
            is_err = "error" in payload or (isinstance(payload.get("exit_code"), int) and payload["exit_code"] != 0)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                    "isError": is_err,
                },
            }
        except Exception as exc:  # noqa: BLE001
            logger.exception("Tool execution failed for %s", tname)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True,
                },
            }
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    logger.info("Starting %s over stdio", SERVER_INFO["name"])
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue
        resp = handle_jsonrpc(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
