#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
sys.path.insert(0, str(LAB_ROOT / "src"))

from cdc_surveillance import lambda_handler, run_live_validation  # type: ignore[import-not-found]

from shared.aws_labs_core.aws_client import default_boto_config
from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict[str, Any]]:
    res = lambda_handler({"mode": "offline"}, None)
    return [
        {
            "id": "positive_cdc_batch_ingests_valid_and_flags_wash_trade",
            "pass": res["iceberg_putrows_accepted"] == 2 and res["wash_trades_flagged"] == 1,
            "summary": {"accepted": res["iceberg_putrows_accepted"], "wash_flagged": res["wash_trades_flagged"]},
        },
        {
            "id": "negative_malformed_cdc_envelope_quarantined_before_iceberg",
            "pass": res["quarantined_count"] == 1,
            "quarantined_count": res["quarantined_count"],
        },
    ]


def _live_checks(_run_id: str, inventory: dict[str, Any], region: str) -> list[dict[str, Any]]:
    outputs = inventory.get("outputs") or {}
    cfg = default_boto_config()
    return run_live_validation(
        cluster_id=outputs["ClusterIdentifier"],
        stream_id=outputs["DsqlStreamIdentifier"],
        table_bucket_arn=outputs["SurveillanceTableBucketArn"],
        dsql_client=boto3.client("dsql", region_name=region, config=cfg),
        s3tables_client=boto3.client("s3tables", region_name=region, config=cfg),
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            negative_control_desc="Malformed negative-notional CDC envelope quarantined before S3 Tables PutRows",
            live_runner=_live_checks,
        )
    )
