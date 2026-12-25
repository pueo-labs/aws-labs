#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
sys.path.insert(0, str(LAB_ROOT / "src"))

from patient_dedup import lambda_handler, run_live_validation  # type: ignore[import-not-found]

from shared.aws_labs_core.aws_client import default_boto_config
from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict[str, Any]]:
    res = lambda_handler({"mode": "offline"}, None)
    by_rec = {x["record_id"]: x["match_id"] for x in res["links"]}
    merged_ok = by_rec["CLINIC-A-101"] == by_rec["CLINIC-B-209"]
    no_false_merge = by_rec["CLINIC-A-101"] != by_rec["CLINIC-C-305"]
    return [
        {
            "id": "positive_duplicate_patient_merged_on_hashed_email_and_dob",
            "pass": merged_ok and res["duplicates_merged"] == 1,
            "golden_clusters": res["golden_patient_clusters"],
        },
        {
            "id": "negative_same_name_different_dob_never_false_merged",
            "pass": no_false_merge,
            "distinct_match_ids": [by_rec["CLINIC-A-101"], by_rec["CLINIC-C-305"]],
        },
    ]


def _live_checks(run_id: str, inventory: dict[str, Any], region: str) -> list[dict[str, Any]]:
    outputs = inventory.get("outputs") or {}
    cfg = default_boto_config()
    return run_live_validation(
        workflow_name=f"CascadeMpiDedup_{run_id}",
        golden_table_arn=outputs["GoldenMpiTableArn"],
        er_client=boto3.client("entityresolution", region_name=region, config=cfg),
        s3tables_client=boto3.client("s3tables", region_name=region, config=cfg),
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            negative_control_desc="Same-name patient with different DOB and email hash kept strictly unmerged",
            live_runner=_live_checks,
        )
    )
