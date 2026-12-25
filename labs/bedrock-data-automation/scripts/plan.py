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
            stack_prefix="bda",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.12,
                "measured": False,
                "single_run": {
                    "bedrock_data_automation_custom_page": {"estimate_usd": 0.04, "unit": "$0.04 per page"},
                    "lambda_s3_dynamodb": {"estimate_usd": 0.005},
                    "total_estimate_usd": 0.045,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "100% pay-per-page and on-demand serverless."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0005},
            },
            permissions_summary=["RouterRole: scoped InvokeDataAutomationAsync + S3 bucket + DynamoDB table"],
            short_lived_resources=[
                "AWS::Bedrock::Blueprint (DOCUMENT) + AWS::Bedrock::DataAutomationProject",
                "AWS::S3::Bucket (1-day expiry) + AWS::DynamoDB::Table (PAY_PER_REQUEST)",
                "AWS::Lambda::Function + LogGroup (1-day retention) + IAM Role",
            ],
            could_incur_charges=["Bedrock Data Automation pages processed", "S3/DynamoDB On-Demand/Lambda"],
        )
    )
