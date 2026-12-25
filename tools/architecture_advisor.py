#!/usr/bin/env python3
"""AWS Data & AI Architecture Decision Advisor ($0.00 AWS spend).

Maps workload constraints (use case, scale, compliance/PII, human-in-the-loop
waits, multi-party sharing, idle budget) to ranked aws-labs blueprints, explicit
'Why Not X?' architectural tradeoffs, and monthly TCO estimates from pricing/us-west-2.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.lab_ctl import compute_tco_comparison

DECISION_PATTERNS: dict[str, dict[str, Any]] = {
    "regulated_copilot": {
        "primary_lab": "regulated-claims-copilot",
        "supporting_labs": ["bedrock-automated-reasoning", "agentcore-member-services"],
        "tco_pattern": "vector_rag",
        "recommended_stack": [
            "Amazon S3 Vectors (isolated policy retrieval)",
            "Amazon Bedrock Automated Reasoning Guardrail (formal SMT verification)",
            "Amazon Bedrock AgentCore Runtime + Gateway Cedar Policy (ENFORCE)",
            "Amazon Aurora DSQL + AWS Lambda Durable Functions (HITL settlement)",
            "Amazon S3 Tables (PutRows immutable Iceberg audit lakehouse)",
        ],
        "why_not_alternatives": [
            {"alternative": "Prompt-only guardrails without Cedar", "reason": "LLMs can be prompt-injected; Cedar enforces hard payout/zone bounds outside the model before Lambda runs."},
            {"alternative": "OpenSearch Serverless (2 OCU floor)", "reason": "~$350.40/mo minimum idle floor vs ~$0.06/GB-mo S3 Vectors."},
            {"alternative": "Long-running ECS agent waiting for human approval", "reason": "Lambda Durable Functions checkpoint and pause at $0.00 idle compute without re-running LLM steps."},
        ],
    },
    "rag_vector_search": {
        "primary_lab": "bedrock-kb-s3vectors",
        "supporting_labs": ["s3-vectors-rag", "regulated-claims-copilot", "bedrock-intelligent-routing"],
        "tco_pattern": "vector_rag",
        "recommended_stack": [
            "Amazon Bedrock Knowledge Base (StorageConfiguration Type=S3_VECTORS) + DataSource (DELETE)",
            "Amazon Bedrock EnforcedGuardrailConfiguration + Titan Embed v2",
            "Amazon S3 Vectors (VectorBucket + float32 cosine Index)",
        ],
        "why_not_alternatives": [
            {"alternative": "OpenSearch Serverless", "reason": "Best when you need sub-20ms high-QPS hybrid lexical+vector search at steady scale; otherwise its ~$350/mo 2-OCU floor wastes budget for bursty or pilot RAG."},
            {"alternative": "Aurora pgvector provisioned", "reason": "Requires provisioned DB instance uptime (~$190/mo+) and HNSW index RAM management."},
        ],
    },
    "lakehouse_iceberg": {
        "primary_lab": "s3-tables-lakehouse",
        "supporting_labs": ["strands-agentcore-lakehouse", "s3-metadata-governance"],
        "tco_pattern": "iceberg_lakehouse",
        "recommended_stack": [
            "Amazon S3 Tables (managed Apache Iceberg + auto-compaction + PutRows)",
            "Amazon Athena WorkGroup (EnforceWorkGroupConfiguration + 100 MB BytesScannedCutoffPerQuery)",
        ],
        "why_not_alternatives": [
            {"alternative": "Unmanaged raw S3 Parquet + manual Glue/EMR compaction", "reason": "S3 Tables automates small-file compaction and snapshot expiry natively with zero cluster ops."},
            {"alternative": "Redshift Provisioned / Always-on Warehouse", "reason": "Fixed hourly node burn vs $0.00/day idle with pruned Athena queries."},
        ],
    },
    "agentic_tool_governance": {
        "primary_lab": "agentcore-gateway-traffic-governance",
        "supporting_labs": ["agentcore-gateway-rules-oauth", "agentcore", "agentcore-member-services", "agentcore-browser-online-eval", "strands-agentcore-lakehouse"],
        "tco_pattern": "prompt_routing",
        "recommended_stack": [
            "Amazon Bedrock AgentCore Runtime / Harness (Memory disabled by default)",
            "Amazon Bedrock AgentCore Gateway + PolicyEngine (Cedar ENFORCE)",
            "AWS Lambda tool targets + formal offline cedarpy proofs",
        ],
        "why_not_alternatives": [
            {"alternative": "Unrestricted IAM role on agent Lambda", "reason": "Cannot express business invariants like 'payout <= 5000' or 'gear_tier == standard' per tool argument."},
            {"alternative": "Managed AgentCore Memory always-on", "reason": "Adds persistent per-record storage/retrieval charges when stateless sessions suffice."},
        ],
    },
    "serverless_ledger_sql": {
        "primary_lab": "aurora-dsql-ledger",
        "supporting_labs": ["dsql-cdc-iceberg-stream", "regulated-claims-copilot"],
        "tco_pattern": "serverless_sql",
        "recommended_stack": [
            "Amazon Aurora DSQL (serverless active-active PostgreSQL-compatible, IAM SigV4 auth only)",
            "AWS Lambda with deterministic OCC SQLSTATE 40001 retry loop",
        ],
        "why_not_alternatives": [
            {"alternative": "Aurora PostgreSQL Provisioned (db.r6g.large)", "reason": "~$189.80/mo baseline idle burn plus Secrets Manager password rotation overhead."},
            {"alternative": "DynamoDB single-table for complex relational clearing", "reason": "DSQL provides native ACID SQL transactions and multi-Region active-active consistency with scale-to-zero DPUs."},
        ],
    },
    "data_governance_pii": {
        "primary_lab": "s3-metadata-governance",
        "supporting_labs": ["datazone-unified-governance", "entity-resolution-patient-dedup", "clean-rooms-privacy-analytics"],
        "tco_pattern": "iceberg_lakehouse",
        "recommended_stack": [
            "Amazon S3 Metadata V2 (AWS-managed Journal + Inventory Iceberg tables)",
            "Amazon Athena WorkGroup with 100 MB scan cutoff + Lambda PII drift auditor",
        ],
        "why_not_alternatives": [
            {"alternative": "Daily batch S3 Inventory CSV dumps", "reason": "S3 Metadata V2 journals object mutations into queryable Iceberg tables within minutes instead of 24 hours."},
        ],
    },
    "multi_party_privacy": {
        "primary_lab": "clean-rooms-privacy-analytics",
        "supporting_labs": ["clean-rooms-ml-id-mapping", "s3-metadata-governance"],
        "tco_pattern": "iceberg_lakehouse",
        "recommended_stack": [
            "AWS Clean Rooms Collaboration + Membership + ConfiguredTable",
            "AWS Clean Rooms PrivacyBudgetTemplate (DIFFERENTIAL_PRIVACY, epsilon budget + k-threshold)",
        ],
        "why_not_alternatives": [
            {"alternative": "Cross-account S3 bucket sharing + ad-hoc SQL", "reason": "Exposes raw partner rows and allows repeated differencing re-identification attacks."},
        ],
    },
    "document_and_finops_ai": {
        "primary_lab": "bedrock-intelligent-routing",
        "supporting_labs": ["bedrock-data-automation", "bedrock-flows-orchestration", "lambda-durable-agent"],
        "tco_pattern": "prompt_routing",
        "recommended_stack": [
            "Amazon Bedrock Intelligent Prompt Router (Nova Lite <-> Nova Pro) + ApplicationInferenceProfile",
            "Amazon Bedrock Data Automation (confidence-gated DOCUMENT Blueprint) + Bedrock Flows",
        ],
        "why_not_alternatives": [
            {"alternative": "Sending 100% of traffic to frontier/Pro models", "reason": "Intelligent Prompt Routing cuts inference spend by >65% while preserving Pro quality on hard tickets."},
        ],
    },
}


def advise_architecture(
    *,
    use_case: str = "regulated_copilot",
    monthly_requests: int = 100_000,
    corpus_gb: float = 10.0,
    compliance_strict: bool = True,
    hitl_hours: float = 0.0,
) -> dict[str, Any]:
    key = use_case if use_case in DECISION_PATTERNS else "regulated_copilot"
    rec = DECISION_PATTERNS[key]
    tco = compute_tco_comparison(
        pattern=rec["tco_pattern"],
        monthly_requests=monthly_requests,
        corpus_gb=corpus_gb,
    )
    add_ons: list[str] = []
    if hitl_hours > 0 and rec["primary_lab"] not in ("lambda-durable-agent", "regulated-claims-copilot"):
        add_ons.append("Add AWS Lambda Durable Functions (labs/lambda-durable-agent) for $0-idle human-in-the-loop pause/replay.")
    if compliance_strict and rec["primary_lab"] not in ("regulated-claims-copilot", "s3-metadata-governance"):
        add_ons.append("Pair with Amazon S3 Metadata V2 (labs/s3-metadata-governance) + 14-rule WAF Policy-as-Code SARIF gate.")

    return {
        "use_case": key,
        "primary_lab": rec["primary_lab"],
        "supporting_labs": rec["supporting_labs"],
        "recommended_stack": rec["recommended_stack"],
        "why_not_alternatives": rec["why_not_alternatives"],
        "contextual_addons": add_ons,
        "monthly_tco_estimate": tco,
        "launch_command": f"python tools/lab_ctl.py run --lab {rec['primary_lab']} --run-id Advisor01 --offline",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="AWS Data & AI Architecture Decision Advisor ($0 AWS spend)")
    parser.add_argument("--use-case", default="regulated_copilot", choices=sorted(DECISION_PATTERNS.keys()))
    parser.add_argument("--monthly-requests", type=int, default=100_000)
    parser.add_argument("--corpus-gb", type=float, default=10.0)
    parser.add_argument("--hitl-hours", type=float, default=0.0)
    args = parser.parse_args()
    print(
        json.dumps(
            advise_architecture(
                use_case=args.use_case,
                monthly_requests=args.monthly_requests,
                corpus_gb=args.corpus_gb,
                hitl_hours=args.hitl_hours,
            ),
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
