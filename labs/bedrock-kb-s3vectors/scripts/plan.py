#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
from shared.aws_labs_core.lab_cli import run_plan_cli

if __name__ == "__main__":
    raise SystemExit(
        run_plan_cli(
            LAB_ROOT,
            stack_prefix="kbvec",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.12,
                "measured": False,
                "single_run": {
                    "bedrock_kb_s3vectors_ingest_and_retrieve": {
                        "estimate_usd": 0.004,
                        "unit": "Titan Embed v2 ($0.02/1M tokens) + KB control plane ($0.00)",
                    },
                    "s3_vectors_put_and_query": {
                        "estimate_usd": 0.002,
                        "unit": "$0.20/GB PUT + $0.004/1M queries + $0.06/GB-mo storage",
                    },
                    "bedrock_guardrail": {
                        "estimate_usd": 0.002,
                        "unit": "$0.15 per 1,000 text units (Guardrail + EnforcedGuardrailConfiguration)",
                    },
                    "s3_storage": {"estimate_usd": 0.001, "unit": "1-day sandbox lifecycle"},
                    "lambda_and_logs": {"estimate_usd": 0.001},
                    "total_estimate_usd": 0.01,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "Zero OpenSearch 2-OCU idle floor; S3 Vectors scales to pennies/zero."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.001},
            },
            permissions_summary=[
                "AmazonBedrockExecutionRoleForKnowledgeBase_<RunId> scoped to Titan Embed v2, DocumentsBucket, and S3 Vectors Index",
                "Least-privilege RetrieverRole scoped to bedrock:Retrieve, bedrock:StartIngestionJob, and bedrock:ApplyGuardrail",
            ],
            short_lived_resources=[
                "AWS::S3Vectors::VectorBucket + AWS::S3Vectors::Index (1024-dim cosine float32) + VectorBucketPolicy",
                "AWS::Bedrock::KnowledgeBase (StorageConfiguration Type=S3_VECTORS) + AWS::Bedrock::DataSource (DataDeletionPolicy=DELETE)",
                "AWS::Bedrock::Guardrail + GuardrailVersion + AWS::Bedrock::EnforcedGuardrailConfiguration",
                "AWS::S3::Bucket (TLS-only, 1-day expiry) + AWS::Lambda::Function + AWS::Logs::LogGroup (7-day retention)",
            ],
            could_incur_charges=[
                "Titan Embed v2 ingestion tokens",
                "Amazon S3 Vectors PUT/query operations",
                "Bedrock Enforced Guardrail evaluations & Lambda invocations",
            ],
        )
    )
