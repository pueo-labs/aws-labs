#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
sys.path.insert(0, str(LAB_ROOT / "src"))

from metadata_auditor import lambda_handler, run_aws_metadata_audit  # type: ignore[import-not-found]

from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict[str, Any]]:
    pos = lambda_handler({"mode": "offline", "partition_pruned": True}, None)["audit"]
    neg = lambda_handler({"mode": "offline", "partition_pruned": False}, None)["audit"]
    return [
        {
            "id": "positive_control_flags_exact_pii_violations",
            "pass": pos["status"] == "SUCCEEDED" and pos["violation_count"] == 2 and pos["compliant_count"] == 2,
            "violation_count": pos["violation_count"],
        },
        {
            "id": "negative_control_athena_100mb_cutoff_cancels_unpruned_scan",
            "pass": neg["status"] == "CANCELLED_BY_WORKGROUP_CUTOFF",
            "bytes_scanned": neg["bytes_scanned"],
        },
    ]


def _live_checks(_run_id: str, inventory: dict[str, Any], region: str) -> list[dict[str, Any]]:
    outputs = inventory.get("outputs") or {}
    bucket = outputs.get("VaultBucketName", "")
    workgroup = outputs.get("AthenaWorkGroupName", "")
    res = run_aws_metadata_audit(
        bucket_name=bucket,
        workgroup=workgroup,
        query_string="SELECT key, encryption_status FROM aws_s3_metadata.journal LIMIT 10",
        region=region,
    )
    return [
        {
            "id": "live_s3_metadata_v2_and_athena_query_submitted",
            "pass": bool(res.get("query_execution_id")),
            "query_execution_id": res.get("query_execution_id"),
        }
    ]


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            negative_control_desc="Unpruned S3 Metadata V2 scan cancelled by 100 MB Athena WorkGroup cutoff",
            live_runner=_live_checks,
        )
    )
