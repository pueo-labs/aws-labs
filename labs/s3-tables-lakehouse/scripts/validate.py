#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
for p in (str(LAB_ROOT), str(LAB_ROOT.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.lakehouse_sim import run_live_validation, simulate_query

from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict]:
    pruned = simulate_query(shipment_date="2026-12-20", corridor_id="NRT-SEA")
    full_scan = simulate_query()
    return [
        {
            "id": "positive_partition_pruned_query_succeeds",
            "pass": pruned["status"] == "SUCCEEDED" and pruned["partitions_scanned"] == 1 and len(pruned["excursions"]) == 2,
            "detail": pruned,
        },
        {
            "id": "negative_unpruned_scan_cancelled_by_cutoff",
            "pass": full_scan["status"] == "CANCELLED_BY_WORKGROUP_CUTOFF" and full_scan["bytes_scanned"] > full_scan["cutoff_bytes"],
            "detail": full_scan,
        },
    ]


def _live_checks(_run_id: str, inv: dict, region: str) -> list[dict]:
    s3t = boto3.client("s3tables", region_name=region)
    ath = boto3.client("athena", region_name=region)
    return run_live_validation(
        table_bucket_arn=inv["outputs"]["TableBucketArn"],
        workgroup_name=inv["outputs"]["AthenaWorkGroupName"],
        s3tables_client=s3t,
        athena_client=ath,
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            live_runner=_live_checks,
            negative_control_desc="Unpruned full scan exceeds Athena 100 MB BytesScannedCutoffPerQuery and is cancelled",
        )
    )
