#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
from shared.aws_labs_core.lab_cli import run_plan_cli  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(
        run_plan_cli(
            LAB_ROOT,
            stack_prefix="s3vec",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.10,
                "measured": False,
                "single_run": {
                    "s3_vectors_put_and_query": {"estimate_usd": 0.001},
                    "bedrock_titan_embed_v2": {"estimate_usd": 0.002},
                    "lambda_and_logs": {"estimate_usd": 0.003},
                    "total_estimate_usd": 0.006,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "No always-on vector cluster; pay-per-GB and per-query."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0001},
            },
            permissions_summary=[
                "RetrieverRole: s3vectors:PutVectors/QueryVectors/GetVectors/DeleteVectors scoped to stack VectorBucket/Index + bedrock:InvokeModel on titan-embed-text-v2:0",
                "ProtocolVectorBucketPolicy: explicit Deny for non-TLS transport",
            ],
            short_lived_resources=[
                "AWS::S3Vectors::VectorBucket (AES256)",
                "AWS::S3Vectors::Index (float32, cosine, NonFilterableMetadataKeys)",
                "AWS::S3Vectors::VectorBucketPolicy (TLS-only)",
                "AWS::Lambda::Function + LogGroup (1-day retention) + IAM Role",
            ],
            could_incur_charges=["S3 Vectors storage & query data processed", "Bedrock Titan Embed v2 tokens", "Lambda & CloudWatch Logs"],
        )
    )
