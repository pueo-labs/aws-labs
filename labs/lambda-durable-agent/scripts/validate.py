#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
for p in (str(LAB_ROOT), str(LAB_ROOT.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.durable_workflow import run_fixture_suite, run_live_validation

from shared.aws_labs_core.lab_cli import run_validate_cli


def _live_checks(run_id: str, inv: dict, region: str) -> list[dict]:
    lam = boto3.client("lambda", region_name=region)
    ddb = boto3.client("dynamodb", region_name=region)
    return run_live_validation(
        function_name=inv["outputs"]["DurableFunctionName"],
        table_name=inv["outputs"]["DossierTableName"],
        run_id=run_id,
        lambda_client=lam,
        dynamodb_client=ddb,
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=lambda _rid: run_fixture_suite(),
            live_runner=_live_checks,
            negative_control_desc="Human rejection halts workflow with 0 filings while checkpoint replay guarantees 1 LLM call",
        )
    )
