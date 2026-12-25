#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
for p in (str(LAB_ROOT), str(LAB_ROOT.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.reasoning_verifier import run_all_cases, run_live_validation

from shared.aws_labs_core.lab_cli import run_validate_cli


def _live_checks(_run_id: str, inv: dict, region: str) -> list[dict]:
    client = boto3.client("bedrock-runtime", region_name=region)
    return run_live_validation(
        inv["outputs"]["GuardrailArn"],
        inv["outputs"]["GuardrailVersion"],
        bedrock_client=client,
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=lambda _rid: run_all_cases(),
            live_runner=_live_checks,
            negative_control_desc="Hallucinated flood coverage and under-deductible coastal claims mathematically refuted (INVALID)",
        )
    )
