#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
for p in (str(LAB_ROOT), str(LAB_ROOT.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.router_sim import evaluate_routing, run_live_validation

from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict]:
    normal = evaluate_routing(complexity_threshold=0.65)
    bad_thresh = evaluate_routing(complexity_threshold=0.99)
    return [
        {"id": "positive_dynamic_routing_saves_cost_zero_misroutes", "pass": normal["misroutes"] == 0 and normal["savings_pct"] > 15.0, "detail": normal},
        {"id": "negative_overly_high_threshold_detects_misroutes", "pass": bad_thresh["misroutes"] >= 2},
    ]


def _live_checks(_run_id: str, inv: dict, region: str) -> list[dict]:
    client = boto3.client("bedrock-runtime", region_name=region)
    return run_live_validation(
        prompt_router_arn=inv["outputs"]["PromptRouterArn"],
        inference_profile_arn=inv["outputs"]["ApplicationInferenceProfileArn"],
        bedrock_client=client,
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            live_runner=_live_checks,
            negative_control_desc="Overly aggressive quality-difference threshold triggers measurable complex-ticket misroutes",
        )
    )
