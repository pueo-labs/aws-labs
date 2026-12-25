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
            stack_prefix="regpilot",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.15,
                "measured": False,
                "single_run": {
                    "s3_vectors_put_and_query": {"estimate_usd": 0.004},
                    "bedrock_automated_reasoning_checks": {"estimate_usd": 0.006},
                    "agentcore_runtime_microvm": {"estimate_usd": 0.008},
                    "agentcore_gateway": {"estimate_usd": 0.001},
                    "agentcore_policy": {"estimate_usd": 0.001},
                    "bedrock_nova_lite": {"estimate_usd": 0.0005},
                    "aurora_dsql_dpu": {"estimate_usd": 0.012},
                    "s3_tables_putrows_and_queries": {"estimate_usd": 0.003},
                    "s3_storage": {"estimate_usd": 0.0005},
                    "lambda_durable_execution_and_checkpoints": {"estimate_usd": 0.0025},
                    "total_estimate_usd": 0.0385,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "All 5 planes scale to zero; no NAT, OpenSearch, or provisioned DB."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.001},
            },
            permissions_summary=[
                "5-plane least-privilege IAM roles (S3 Vectors, Bedrock Guardrail, AgentCore Runtime/Gateway, DSQL, S3 Tables PutRows)"
            ],
            short_lived_resources=[
                "AWS::S3Vectors::VectorBucket + Index + VectorBucketPolicy (TLS-only)",
                "AWS::Bedrock::AutomatedReasoningPolicy + Version + Guardrail + Version",
                "AWS::BedrockAgentCore::Runtime (Python 3.13) + Gateway + PolicyEngine + Cedar Policies (ENFORCE)",
                "AWS::DSQL::Cluster (DeletionProtectionEnabled=false) + AWS::Lambda::Function (DurableConfig + JSON Logs + X-Ray)",
                "AWS::S3Tables::TableBucket + Namespace + Table (ICEBERG) + AWS::S3::Bucket (TLS-only, 1-day expiry)",
            ],
            could_incur_charges=[
                "S3 Vectors storage & queries",
                "Bedrock Automated Reasoning Guardrail & Nova Lite tokens",
                "AgentCore Runtime, Gateway & Cedar Policy",
                "Aurora DSQL DPUs, Lambda Durable checkpoints, and S3 Tables PutRows",
            ],
        )
    )
