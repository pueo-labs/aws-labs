#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
sys.path.insert(0, str(LAB_ROOT / "src"))

from lookalike_engine import lambda_handler, run_live_validation  # type: ignore[import-not-found]

from shared.aws_labs_core.aws_client import default_boto_config
from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict[str, Any]]:
    res = lambda_handler({"mode": "offline"}, None)
    return [
        {
            "id": "positive_compliant_lookalike_audience_generated",
            "pass": res["generated_count"] == 1 and res["results"][0]["generated_audience_size"] == 720,
            "generated_count": res["generated_count"],
        },
        {
            "id": "negative_small_seed_suppressed_and_raw_id_export_blocked",
            "pass": res["blocked_or_suppressed_count"] == 2 and all(not r["raw_ids_exposed"] for r in res["results"]),
            "blocked_or_suppressed_count": res["blocked_or_suppressed_count"],
        },
    ]


def _live_checks(_run_id: str, inventory: dict[str, Any], region: str) -> list[dict[str, Any]]:
    outputs = inventory.get("outputs") or {}
    cfg = default_boto_config()
    tpl_arn = outputs["AnalysisTemplateArn"]
    return run_live_validation(
        training_dataset_arn=outputs["TrainingDatasetArn"],
        membership_id=outputs["CollaborationIdentifier"],
        analysis_template_id=tpl_arn.rsplit("/", 1)[-1],
        cleanroomsml_client=boto3.client("cleanroomsml", region_name=region, config=cfg),
        cleanrooms_client=boto3.client("cleanrooms", region_name=region, config=cfg),
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            negative_control_desc="Small seed (<25) suppressed and raw partner user ID export strictly blocked",
            live_runner=_live_checks,
        )
    )
