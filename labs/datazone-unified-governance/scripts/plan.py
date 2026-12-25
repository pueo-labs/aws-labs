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
            stack_prefix="dzgov",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.12,
                "measured": False,
                "single_run": {
                    "datazone_governance_catalog": {"estimate_usd": 0.004, "unit": "$0.10 per 1,000 metadata API calls"},
                    "glue_and_s3_1day": {"estimate_usd": 0.001, "unit": "Glue Catalog + 1-day TLS S3 bucket"},
                    "lambda_and_logs": {"estimate_usd": 0.001},
                    "total_estimate_usd": 0.006,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "Serverless DataZone V2 catalog control plane scales to pennies/zero when idle."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.001},
            },
            permissions_summary=[
                "DataZoneDomainRole scoped strictly to DataProductGlueDb/CreditRiskGlueTable",
                "DomainUnit PolicyGrant enforces scoped project governance without broad admin privileges",
            ],
            short_lived_resources=[
                "AWS::DataZone::Domain (V2) + DomainUnit + Project + PolicyGrant",
                "AWS::Glue::Database + AWS::Glue::Table + AWS::S3::Bucket (TLS-only, 1-day expiry)",
                "AWS::Lambda::Function + AWS::Logs::LogGroup (7-day retention)",
            ],
            could_incur_charges=[
                "DataZone catalog API calls & metadata storage",
                "Glue Data Catalog & Lambda invocations",
            ],
        )
    )
