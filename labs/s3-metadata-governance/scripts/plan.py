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
            stack_prefix="s3meta",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.12,
                "measured": False,
                "single_run": {
                    "s3_metadata_journal_and_inventory": {
                        "estimate_usd": 0.004,
                        "unit": "$0.30 per million journal updates + S3 Standard storage",
                    },
                    "athena_metadata_audit_queries": {
                        "estimate_usd": 0.001,
                        "unit": "$5.00 per TB scanned (10 MB min, 100 MB cutoff)",
                    },
                    "lambda_and_logs": {"estimate_usd": 0.001},
                    "total_estimate_usd": 0.006,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "1-day S3 lifecycle expiry and 7-day journal expiration; destroy after validation."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.001},
            },
            permissions_summary=[
                "Least-privilege IAM role for s3:GetBucketMetadataConfiguration and scoped Athena WorkGroup execution"
            ],
            short_lived_resources=[
                "AWS::S3::Bucket (S3 Metadata V2 Journal + Inventory tables, AES256, 1-day expiry)",
                "AWS::Athena::WorkGroup (BytesScannedCutoffPerQuery = 100 MB, EnforceWorkGroupConfiguration = true)",
                "AWS::Athena::NamedQuery + AWS::Lambda::Function + AWS::Logs::LogGroup (7-day retention)",
            ],
            could_incur_charges=[
                "S3 Metadata V2 journal/inventory table updates",
                "Athena bytes scanned",
                "Lambda invocations & CloudWatch Logs",
            ],
        )
    )
