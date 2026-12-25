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
            stack_prefix="dsqlcdc",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.15,
                "measured": False,
                "single_run": {
                    "aurora_dsql_dpu": {"estimate_usd": 0.005, "unit": "$8.00/1M DPU + $0.33/GB-mo"},
                    "aurora_dsql_cdc_stream": {"estimate_usd": 0.002, "unit": "$0.02/GB CDC records"},
                    "kinesis_on_demand_1hr": {"estimate_usd": 0.04, "unit": "$0.04/stream-hour ON_DEMAND (destroy after run)"},
                    "s3_tables_putrows_and_queries": {"estimate_usd": 0.002, "unit": "S3 Tables Iceberg storage + PutRows"},
                    "lambda_and_logs": {"estimate_usd": 0.001},
                    "total_estimate_usd": 0.05,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "Must destroy Kinesis ON_DEMAND stream immediately after sandbox run ($0.04/hr if left running)."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.96},
                "excluded_by_default": [
                    "NAT Gateway",
                    "Hosted UI",
                    "Managed AgentCore Memory",
                    "Provisioned capacity",
                ],
            },
            permissions_summary=[
                "DsqlStreamWriterRole (dsql.amazonaws.com) scoped strictly to CdcKinesisStream PutRecord/PutRecords",
                "CdcConsumerRole + S3 Tables TableBucketPolicy & TablePolicy restricting s3tables:PutRows to CdcConsumerRole only",
            ],
            short_lived_resources=[
                "AWS::DSQL::Cluster (DeletionProtectionEnabled=false) + AWS::DSQL::Stream (JSON CDC)",
                "AWS::Kinesis::Stream (ON_DEMAND, KMS encrypted, 24h retention)",
                "AWS::S3Tables::TableBucket + TableBucketPolicy + Namespace + Table (ICEBERG) + TablePolicy",
                "AWS::Lambda::Function + EventSourceMapping + AWS::Logs::LogGroup (7-day retention)",
            ],
            could_incur_charges=[
                "Kinesis ON_DEMAND active stream-hour ($0.04/hr until destroyed)",
                "Aurora DSQL DPUs and CDC stream GB",
                "S3 Tables PutRows & Lambda invocations",
            ],
        )
    )
