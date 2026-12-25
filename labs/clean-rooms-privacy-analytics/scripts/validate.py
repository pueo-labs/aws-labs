#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
for p in (str(LAB_ROOT), str(LAB_ROOT.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.privacy_accountant import run_fixture_suite, run_live_validation

from shared.aws_labs_core.lab_cli import run_validate_cli


def _live_checks(_run_id: str, inv: dict, region: str) -> list[dict]:
    cr = boto3.client("cleanrooms", region_name=region)
    return run_live_validation(
        membership_id=inv["outputs"]["MembershipId"],
        output_bucket=inv["outputs"]["CohortBucketName"],
        cleanrooms_client=cr,
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=lambda _rid: run_fixture_suite(),
            live_runner=_live_checks,
            negative_control_desc="Small cohort suppressed under k-threshold, epsilon exhaustion blocked, raw row SELECT denied",
        )
    )
