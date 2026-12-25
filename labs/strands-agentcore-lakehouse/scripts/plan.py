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
            stack_prefix="strands",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.14,
                "measured": False,
                "single_run": {
                    "agentcore_runtime_microvm": {"estimate_usd": 0.008, "unit": "$0.0895/vCPU-hr active"},
                    "agentcore_gateway": {"estimate_usd": 0.001, "unit": "$0.005/1,000 tool invocations"},
                    "agentcore_policy": {"estimate_usd": 0.001, "unit": "$0.025/1,000 Cedar evaluations"},
                    "bedrock_nova_lite": {"estimate_usd": 0.0005, "unit": "$0.06 in / $0.24 out per 1M tokens"},
                    "s3_tables_putrows_and_queries": {"estimate_usd": 0.003, "unit": "S3 Tables PutRows + Iceberg compaction"},
                    "s3_storage": {"estimate_usd": 0.0005, "unit": "1-day runtime code bucket"},
                    "lambda_and_logs": {"estimate_usd": 0.001},
                    "total_estimate_usd": 0.015,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "300s idle runtime timeout + serverless S3 Tables; destroy after run."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0005},
            },
            permissions_summary=[
                "Least-privilege AgentCore Runtime role, Gateway Cedar policy role, and Lambda s3tables:PutRows role"
            ],
            short_lived_resources=[
                "AWS::BedrockAgentCore::Runtime (Python 3.13 code config, 300s idle timeout, PUBLIC network, zero NAT)",
                "AWS::BedrockAgentCore::Gateway + PolicyEngine + Cedar Policies (ENFORCE)",
                "AWS::S3Tables::TableBucket + Namespace + Table (ICEBERG, auto-compaction, 24h snapshot expiry)",
                "AWS::S3::Bucket (1-day code artifact expiry) + AWS::Lambda::Function + AWS::Logs::LogGroup (7-day retention)",
            ],
            could_incur_charges=[
                "AgentCore Runtime active execution",
                "AgentCore Gateway & Cedar Policy evaluations",
                "S3 Tables PutRows ingestion & compaction",
                "Lambda & CloudWatch Logs",
            ],
        )
    )
