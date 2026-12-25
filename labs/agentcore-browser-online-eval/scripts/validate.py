#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
sys.path.insert(0, str(LAB_ROOT / "src"))

from browser_auditor import lambda_handler, run_live_validation  # type: ignore[import-not-found]

from shared.aws_labs_core.aws_client import default_boto_config
from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict[str, Any]]:
    res = lambda_handler({"mode": "offline"}, None)
    return [
        {
            "id": "positive_signed_allowlisted_fare_scores_1_0",
            "pass": res["passed_count"] == 1 and res["results"][0]["score"] == 1.0,
            "result": res["results"][0],
        },
        {
            "id": "negative_drip_fee_and_unapproved_domain_score_0_0",
            "pass": res["failed_count"] == 2 and all(r["score"] == 0.0 for r in res["results"][1:]),
            "failed_count": res["failed_count"],
        },
    ]


def _live_checks(_run_id: str, inventory: dict[str, Any], region: str) -> list[dict[str, Any]]:
    outputs = inventory.get("outputs") or {}
    cfg = default_boto_config()
    return run_live_validation(
        browser_id=outputs["BrowserId"],
        evaluator_id=outputs["EvaluatorId"],
        agentcore_client=boto3.client("bedrock-agentcore", region_name=region, config=cfg),
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            negative_control_desc="Hidden drip fee (+$74) and untrusted redirect domain scored 0.0 by Online Evaluation rubric",
            live_runner=_live_checks,
        )
    )
