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
            stack_prefix="durag",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.06,
                "measured": False,
                "single_run": {
                    "lambda_durable_execution_and_checkpoints": {"estimate_usd": 0.001},
                    "bedrock_nova_lite": {"estimate_usd": 0.002},
                    "dynamodb_on_demand_and_logs": {"estimate_usd": 0.001},
                    "total_estimate_usd": 0.004,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "Suspended durable waits bill $0 idle compute."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0002},
            },
            permissions_summary=["DurableAgentRole: scoped bedrock:InvokeModel (Nova Lite) + DynamoDB table"],
            short_lived_resources=[
                "AWS::Lambda::Function (DurableConfig: ExecutionTimeout=3600, RetentionPeriodInDays=1)",
                "AWS::DynamoDB::Table (PAY_PER_REQUEST) + LogGroup (1-day retention) + IAM Role",
            ],
            could_incur_charges=["Lambda Durable Function invocations/checkpoints", "Bedrock Nova Lite", "DynamoDB On-Demand"],
        )
    )
