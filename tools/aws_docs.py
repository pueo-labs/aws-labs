#!/usr/bin/env python3
"""Zero-credential AWS Documentation, API Reference, Regional Availability & WAF CLI.

Provides deterministic local + optional public-HTTPS AWS documentation lookup,
botocore 1.45.8 API reference inspection, cfn-lint 1.64.0 multi-Region resource
availability matrix checks, and AWS Well-Architected Framework (6-pillar) checklists
with $0.00 AWS spend.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Curated authoritative AWS official docs index for Data, AI & Well-Architected (all public docs.aws.amazon.com / aws.amazon.com)
OFFICIAL_AWS_DOCS: list[dict[str, Any]] = [
    {
        "id": "waf-overview",
        "topic": "well-architected",
        "title": "AWS Well-Architected Framework (6 Pillars)",
        "url": "https://docs.aws.amazon.com/wellarchitected/latest/framework/welcome.html",
        "keywords": ["waf", "well-architected", "best practices", "pillars", "architecture"],
    },
    {
        "id": "waf-genai-lens",
        "topic": "well-architected",
        "title": "Generative AI Lens - AWS Well-Architected Framework",
        "url": "https://docs.aws.amazon.com/wellarchitected/latest/generative-ai-lens/generative-ai-lens.html",
        "keywords": ["genai", "llm", "bedrock", "agents", "guardrails", "waf", "best practices"],
    },
    {
        "id": "waf-data-analytics-lens",
        "topic": "well-architected",
        "title": "Data Analytics Lens - AWS Well-Architected Framework",
        "url": "https://docs.aws.amazon.com/wellarchitected/latest/analytics-lens/welcome.html",
        "keywords": ["data", "lakehouse", "iceberg", "athena", "s3", "waf", "analytics"],
    },
    {
        "id": "agentcore-overview",
        "topic": "agentcore",
        "title": "Amazon Bedrock AgentCore Developer Guide (Runtime, Harness, Gateway, Policy)",
        "url": "https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html",
        "keywords": ["agentcore", "runtime", "harness", "gateway", "cedar", "policy", "code interpreter", "evaluator"],
    },
    {
        "id": "agentcore-policy",
        "topic": "agentcore",
        "title": "Amazon Bedrock AgentCore Policy & Cedar Schema Constraints",
        "url": "https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/use-gateway-with-policy.html",
        "keywords": ["cedar", "policy", "gateway", "enforce", "authorization", "agentcore"],
    },
    {
        "id": "s3-vectors",
        "topic": "storage-ai",
        "title": "Amazon S3 Vectors User Guide",
        "url": "https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-vectors.html",
        "keywords": ["s3", "vectors", "rag", "embeddings", "cosine", "vectorbucket"],
    },
    {
        "id": "s3-tables",
        "topic": "storage-ai",
        "title": "Amazon S3 Tables (Managed Apache Iceberg & PutRows Streaming)",
        "url": "https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-tables.html",
        "keywords": ["s3", "tables", "iceberg", "putrows", "compaction", "lakehouse"],
    },
    {
        "id": "s3-metadata",
        "topic": "storage-ai",
        "title": "Amazon S3 Metadata V2 (Live Journal & Inventory Tables)",
        "url": "https://docs.aws.amazon.com/AmazonS3/latest/userguide/metadata-tables-overview.html",
        "keywords": ["s3", "metadata", "journal", "inventory", "governance", "pii"],
    },
    {
        "id": "aurora-dsql",
        "topic": "databases",
        "title": "Amazon Aurora DSQL User Guide (IAM Auth & OCC 40001)",
        "url": "https://docs.aws.amazon.com/aurora-dsql/latest/userguide/what-is-aurora-dsql.html",
        "keywords": ["dsql", "aurora", "sql", "occ", "sigv4", "serverless", "ledger"],
    },
    {
        "id": "bedrock-automated-reasoning",
        "topic": "bedrock",
        "title": "Amazon Bedrock Guardrails - Automated Reasoning Checks",
        "url": "https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-automated-reasoning-checks.html",
        "keywords": ["bedrock", "guardrail", "automated reasoning", "smt", "verification", "hallucination"],
    },
    {
        "id": "bedrock-data-automation",
        "topic": "bedrock",
        "title": "Amazon Bedrock Data Automation (Blueprints & Projects)",
        "url": "https://docs.aws.amazon.com/bedrock/latest/userguide/bda.html",
        "keywords": ["bda", "bedrock", "document", "multimodal", "blueprint", "extraction"],
    },
    {
        "id": "bedrock-prompt-routing",
        "topic": "bedrock",
        "title": "Amazon Bedrock Intelligent Prompt Routing & Application Inference Profiles",
        "url": "https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-routing.html",
        "keywords": ["routing", "inference profile", "nova", "finops", "cost", "bedrock"],
    },
    {
        "id": "bedrock-flows",
        "topic": "bedrock",
        "title": "Amazon Bedrock Flows (Declarative Serverless AI Workflows)",
        "url": "https://docs.aws.amazon.com/bedrock/latest/userguide/flows.html",
        "keywords": ["flows", "dag", "workflow", "orchestration", "bedrock"],
    },
    {
        "id": "lambda-durable",
        "topic": "compute",
        "title": "AWS Lambda Durable Functions (Checkpoint & Replay)",
        "url": "https://docs.aws.amazon.com/lambda/latest/dg/durable-functions.html",
        "keywords": ["lambda", "durable", "checkpoint", "replay", "hitl", "human-in-the-loop"],
    },
    {
        "id": "clean-rooms-dp",
        "topic": "analytics",
        "title": "AWS Clean Rooms Differential Privacy",
        "url": "https://docs.aws.amazon.com/clean-rooms/latest/userguide/differential-privacy.html",
        "keywords": ["clean rooms", "differential privacy", "epsilon", "cohort", "collaboration"],
    },
    {
        "id": "cfn-template-ref",
        "topic": "iac",
        "title": "AWS CloudFormation Resource and Property Types Reference",
        "url": "https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/Welcome.html",
        "keywords": ["cloudformation", "cfn", "iac", "template", "schema"],
    },
    {
        "id": "aws-knowledge-mcp",
        "topic": "mcp",
        "title": "AWS Knowledge MCP Server (Official Remote Documentation MCP)",
        "url": "https://knowledge-mcp.global.api.aws",
        "keywords": ["mcp", "knowledge", "docs", "agent", "awslabs"],
    },
]

WAF_PILLARS: dict[str, dict[str, Any]] = {
    "security": {
        "pillar": "Security",
        "core_principles": [
            "Least-privilege IAM roles per actor with aws:SourceAccount/SourceArn conditions; zero wildcard Action:* or AdministratorAccess.",
            "Enforce TLS in transit via S3 BucketPolicy (Deny aws:SecureTransport: false) and BucketOwnerEnforced.",
            "Authorize agent tool mutations deterministically outside the LLM via Cedar PolicyEngine (ENFORCE).",
            "Encrypt data at rest (SSE-S3/KMS, DynamoDB SSE), block all S3 public access, and pin Cognito UserPoolTier: LITE with AllowAdminCreateUserOnly: true.",
        ],
        "automated_repo_gates": ["tools/policy_gate.py --strict --sarif", "tools/prove_all_cedar.py", "policies/aws_labs.guard"],
    },
    "reliability": {
        "pillar": "Reliability",
        "core_principles": [
            "Configure bounded botocore connect/read timeouts and standard retries (shared/aws_labs_core/aws_client.py).",
            "Use idempotency tokens (Athena ClientRequestToken, DynamoDB ConditionExpression, OCC 40001 retry loops).",
            "Persist early run inventory before CloudFormation waits; empty S3 buckets before stack deletion; verify teardown with 3-valued classify_teardown (unknown != clean).",
            "Use native Lambda DurableConfig checkpoint-and-replay for multi-hour human approvals without duplicate LLM calls.",
        ],
        "automated_repo_gates": ["pytest tests/ labs/", "labs/agentcore/tests/test_qualification_offline.py"],
    },
    "operational_excellence": {
        "pillar": "Operational Excellence",
        "core_principles": [
            "Enable native Lambda structured JSON logging (LoggingConfig.LogFormat: JSON) and X-Ray trace propagation (TracingConfig.Mode: PassThrough/Active).",
            "Bind published evidence claims to exact infra/template.yaml SHA-256 digests (tools/aws_research.py claim-audit).",
            "Automate weekly AWS launch radar diffing and SARIF 2.1.0 policy scans in CI.",
        ],
        "automated_repo_gates": ["tools/policy_gate.py --strict", "tools/aws_research.py claim-audit", "tools/aws_research.py generate-matrix"],
    },
    "performance_efficiency": {
        "pillar": "Performance Efficiency",
        "core_principles": [
            "Use purpose-built serverless engines: S3 Vectors for cosine RAG, S3 Tables Iceberg with auto-compaction & PutRows streaming, Aurora DSQL for active-active SQL.",
            "Route simple prompts to Amazon Nova Lite and complex prompts to Nova Pro via Bedrock Intelligent Prompt Routing.",
            "Enforce partition pruning and non-filterable metadata keys on vector/Iceberg workloads.",
        ],
        "automated_repo_gates": ["labs/*/scripts/validate.py --offline", "tests/test_aws_sdk_wire_contracts.py"],
    },
    "cost_optimization": {
        "pillar": "Cost Optimization",
        "core_principles": [
            "Zero idle burn by default: no NAT Gateways, no OpenSearch OCU floors, no provisioned DBs, no always-on managed AgentCore Memory.",
            "Enforce Athena BytesScannedCutoffPerQuery <= 100 MB, CloudWatch LogGroup RetentionInDays <= 7, and 1-day S3 sandbox expiry.",
            "Verify every billable AWS::* resource in template.yaml maps to an explicit plan.py price_card entry and dated pricing/us-west-2.json SKU.",
            "Compare frugal vs always-on TCO across 1k-10M req/mo before promoting pilots (tools/lab_ctl.py /api/tco).",
        ],
        "automated_repo_gates": ["tools/policy_gate.py --strict", "tools/aws_research.py pricing-audit", "tools/aws_research.py price-drift"],
    },
    "sustainability": {
        "pillar": "Sustainability",
        "core_principles": [
            "Favor scale-to-zero serverless compute (Lambda, DSQL, S3 Vectors, S3 Tables, AgentCore Runtime with 300s idle timeout) to eliminate 24x7 idle utilization.",
            "Expire transient logs, snapshots (24h Iceberg retention), and test artifacts automatically via lifecycle policies.",
        ],
        "automated_repo_gates": ["tools/policy_gate.py --strict"],
    },
}


def _strip_html(raw_html: str) -> str:
    cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def cmd_docs_search(args: argparse.Namespace) -> int:
    q = (args.query or "").strip().lower()
    topic = (args.topic or "").strip().lower()
    matches = []
    for entry in OFFICIAL_AWS_DOCS:
        if topic and entry["topic"] != topic:
            continue
        haystack = " ".join([entry["id"], entry["topic"], entry["title"], *entry["keywords"]]).lower()
        if not q or all(tok in haystack for tok in q.split()):
            matches.append(entry)

    fetched_excerpt = None
    if args.fetch and matches:
        target_url = matches[0]["url"]
        if target_url.startswith("https://docs.aws.amazon.com/"):
            try:
                req = urllib.request.Request(target_url, headers={"User-Agent": "aws-labs-docs-researcher/1.0"})
                with urllib.request.urlopen(req, timeout=12) as resp:
                    text = _strip_html(resp.read().decode("utf-8", errors="replace"))
                fetched_excerpt = {"url": target_url, "excerpt": text[:1200]}
            except Exception as exc:  # noqa: BLE001
                fetched_excerpt = {"url": target_url, "error": str(exc)}

    print(
        json.dumps(
            {
                "query": q,
                "topic": topic or "all",
                "count": len(matches),
                "mcp_recommendation": (
                    "Keep .mcp.json local-only (aws-labs-local); for optional live AWS doc search, "
                    "configure aws-knowledge-mcp in a separate explicitly approved external profile "
                    "per policies/mcp_external_profiles.json."
                ),
                "docs": matches,
                **({"live_excerpt": fetched_excerpt} if fetched_excerpt else {}),
            },
            indent=2,
        )
    )
    return 0


def cmd_regional_matrix(args: argparse.Namespace) -> int:
    """Check CloudFormation resource type availability across AWS Regions using cfn-lint schemas ($0 spend)."""
    from cfnlint.schema import PROVIDER_SCHEMA_MANAGER

    regions = args.regions or ["us-west-2", "us-east-1", "eu-west-1", "ap-northeast-1"]
    availability: dict[str, bool] = {}
    for reg in regions:
        types = set(PROVIDER_SCHEMA_MANAGER.get_resource_types(reg))
        availability[reg] = args.resource_type in types

    print(
        json.dumps(
            {
                "resource_type": args.resource_type,
                "source": "cfn-lint bundled CloudFormation regional provider schemas (zero AWS credentials)",
                "availability": availability,
                "available_count": sum(1 for v in availability.values() if v),
                "regions_checked": len(regions),
            },
            indent=2,
        )
    )
    return 0


def cmd_api_ref(args: argparse.Namespace) -> int:
    """Inspect botocore service API documentation and exact parameter shapes offline ($0 spend)."""
    from botocore.loaders import Loader
    from botocore.model import ServiceModel

    loader = Loader(extra_search_paths=[Loader.BUILTIN_DATA_PATH], include_default_search_paths=False)
    avail = loader.list_available_services("service-2")
    if args.service not in avail:
        similar = [s for s in avail if args.service.lower() in s.lower()][:15]
        print(json.dumps({"error": f"Unknown service '{args.service}'", "similar_services": similar}, indent=2))
        return 1

    service_model = ServiceModel(loader.load_service_model(args.service, "service-2"))
    ops = sorted(service_model.operation_names)
    if args.search:
        ops = [o for o in ops if args.search.lower() in o.lower()]
    if not args.operation:
        print(
            json.dumps(
                {
                    "service": args.service,
                    "api_version": service_model.api_version,
                    "operation_count": len(ops),
                    "operations": ops,
                },
                indent=2,
            )
        )
        return 0

    if args.operation not in service_model.operation_names:
        similar = [o for o in service_model.operation_names if args.operation.lower() in o.lower()][:10]
        print(json.dumps({"error": f"Operation '{args.operation}' not found", "similar": similar}, indent=2))
        return 1

    model = service_model.operation_model(args.operation)
    in_shape = model.input_shape
    out_shape = model.output_shape
    doc_clean = _strip_html(model.documentation or "")[:600]
    print(
        json.dumps(
            {
                "service": args.service,
                "api_version": service_model.api_version,
                "operation": args.operation,
                "summary": doc_clean,
                "input_required": list(in_shape.required_members) if in_shape else [],
                "input_members": {
                    k: {
                        "type": v.type_name,
                        "enum": getattr(v, "enum", None),
                        "min": v.metadata.get("min"),
                        "max": v.metadata.get("max"),
                    }
                    for k, v in (in_shape.members.items() if in_shape else [])
                },
                "output_members": {k: v.type_name for k, v in (out_shape.members.items() if out_shape else [])},
            },
            indent=2,
        )
    )
    return 0


def cmd_waf_checklist(args: argparse.Namespace) -> int:
    p = (args.pillar or "all").lower()
    if p == "all":
        payload = {"framework": "AWS Well-Architected Framework (6 Pillars)", "pillars": WAF_PILLARS}
    elif p in WAF_PILLARS:
        payload = {"framework": "AWS Well-Architected Framework", "pillar": WAF_PILLARS[p]}
    else:
        print(json.dumps({"error": f"Unknown pillar '{p}'", "valid": sorted(WAF_PILLARS.keys())}, indent=2))
        return 1
    print(json.dumps(payload, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Zero-credential AWS Docs, API Reference, Regional Matrix & WAF CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ds = sub.add_parser("docs-search", help="Search curated official AWS Data/AI & WAF docs (optional --fetch)")
    p_ds.add_argument("query", nargs="?", default="")
    p_ds.add_argument("--topic", default="")
    p_ds.add_argument("--fetch", action="store_true", help="Fetch live public HTML excerpt from docs.aws.amazon.com")
    p_ds.set_defaults(func=cmd_docs_search)

    p_rm = sub.add_parser("regional-matrix", help="Check CFN resource availability across AWS Regions offline")
    p_rm.add_argument("resource_type", help="e.g. AWS::S3Vectors::Index")
    p_rm.add_argument("--regions", nargs="*", default=None)
    p_rm.set_defaults(func=cmd_regional_matrix)

    p_ar = sub.add_parser("api-ref", help="Inspect botocore API docs and exact parameter shapes offline")
    p_ar.add_argument("service", help="e.g. s3tables, s3vectors, dsql, bedrock-agentcore")
    p_ar.add_argument("operation", nargs="?", default="")
    p_ar.add_argument("--search", default="")
    p_ar.set_defaults(func=cmd_api_ref)

    p_wc = sub.add_parser("waf-checklist", help="Output AWS Well-Architected 6-pillar checklist mapped to repo gates")
    p_wc.add_argument("--pillar", default="all")
    p_wc.set_defaults(func=cmd_waf_checklist)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
