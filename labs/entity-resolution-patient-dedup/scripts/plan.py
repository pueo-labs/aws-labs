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
            stack_prefix="ermpi",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.14,
                "measured": False,
                "single_run": {
                    "entity_resolution_rule_matching": {"estimate_usd": 0.005, "unit": "$0.25 per 1,000 records rule-matched"},
                    "s3_tables_putrows_and_queries": {"estimate_usd": 0.002, "unit": "S3 Tables Iceberg storage + PutRows"},
                    "glue_and_s3_1day": {"estimate_usd": 0.001, "unit": "Glue Data Catalog + 1-day staging S3"},
                    "lambda_and_logs": {"estimate_usd": 0.001},
                    "total_estimate_usd": 0.009,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "Zero cluster idle spend; 1-day S3 lifecycle expiration."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.001},
            },
            permissions_summary=[
                "EntityResolutionRole (entityresolution.amazonaws.com) scoped strictly to PatientCatalogDb/PatientIntakeTable and StagingBucket",
                "DedupLambdaRole + MpiTableBucketPolicy scoping s3tables:PutTableData strictly to GoldenMpiTable",
            ],
            short_lived_resources=[
                "AWS::EntityResolution::SchemaMapping (Hashed email PII) + AWS::EntityResolution::MatchingWorkflow (RULE_MATCHING)",
                "AWS::Glue::Database + AWS::Glue::Table + AWS::S3::Bucket (TLS-only, 1-day expiry)",
                "AWS::S3Tables::TableBucket + TableBucketPolicy + Namespace + Table (ICEBERG) + AWS::Lambda::Function + AWS::Logs::LogGroup (7d)",
            ],
            could_incur_charges=[
                "AWS Entity Resolution records processed",
                "S3 Tables PutRows & Glue Catalog metadata",
                "Lambda invocations & CloudWatch Logs",
            ],
        )
    )
