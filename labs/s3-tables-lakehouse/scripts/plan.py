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
            stack_prefix="s3tbl",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.15,
                "measured": False,
                "single_run": {
                    "s3_tables_requests_and_compaction": {"estimate_usd": 0.004},
                    "athena_pruned_queries": {"estimate_usd": 0.001, "unit": "$5.00 per TB scanned (10 MB min)"},
                    "total_estimate_usd": 0.005,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "Serverless S3 Tables + Athena; no running cluster."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0005},
            },
            permissions_summary=["Operator IAM permissions for S3 Tables Iceberg writes and Athena WorkGroup execution"],
            short_lived_resources=[
                "AWS::S3Tables::TableBucket (AES256 + 1-day unreferenced file removal)",
                "AWS::S3Tables::Namespace + AWS::S3Tables::Table (ICEBERG + auto compaction)",
                "AWS::Athena::WorkGroup (BytesScannedCutoffPerQuery = 100 MB, EnforceWorkGroupConfiguration = true)",
                "AWS::Athena::NamedQuery + AWS::S3::Bucket (1-day results expiry)",
            ],
            could_incur_charges=["S3 Tables storage/compaction/requests", "Athena bytes scanned"],
        )
    )
