#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
for p in (str(LAB_ROOT), str(LAB_ROOT.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.claims_router import run_fixture_suite, run_live_validation

from shared.aws_labs_core.lab_cli import run_validate_cli


def _live_checks(_run_id: str, inv: dict, region: str) -> list[dict]:
    sts = boto3.client("sts", region_name=region)
    acct = sts.get_caller_identity()["Account"]
    profile_arn = f"arn:aws:bedrock:{region}:{acct}:data-automation-profile/us.data-automation-v1"
    bda = boto3.client("bedrock-data-automation-runtime", region_name=region)
    ddb = boto3.client("dynamodb", region_name=region)
    return run_live_validation(
        bucket_name=inv["outputs"]["ClaimsBucketName"],
        project_arn=inv["outputs"]["BdaProjectArn"],
        profile_arn=profile_arn,
        table_name=inv["outputs"]["ClaimsTableName"],
        bda_client=bda,
        dynamodb_client=ddb,
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=lambda _rid: run_fixture_suite(),
            live_runner=_live_checks,
            negative_control_desc="Low-confidence, safety-hazard, and incomplete-schema extractions never auto-approve",
        )
    )
