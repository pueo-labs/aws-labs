#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
sys.path.insert(0, str(LAB_ROOT / "src"))

from traffic_governor import lambda_handler, run_live_validation  # type: ignore[import-not-found]

from shared.aws_labs_core.aws_client import default_boto_config
from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict[str, Any]]:
    res = lambda_handler({"mode": "offline"}, None)
    return [
        {
            "id": "positive_enterprise_credit_within_quota_and_cedar_allowed",
            "pass": res["allowed_count"] == 1,
            "allowed_count": res["allowed_count"],
        },
        {
            "id": "negative_runaway_agent_throttled_429_and_cedar_blocks_escalation",
            "pass": res["throttled_count"] == 1 and res["cedar_denied_count"] == 2,
            "throttled_count": res["throttled_count"],
            "cedar_denied_count": res["cedar_denied_count"],
        },
    ]


def _live_checks(run_id: str, inventory: dict[str, Any], region: str) -> list[dict[str, Any]]:
    outputs = inventory.get("outputs") or {}
    cfg = default_boto_config()
    gw_arn = outputs["GatewayArn"]
    gw_id = gw_arn.rsplit("/", 1)[-1]
    return run_live_validation(
        workload_name=f"solari-tenant-id-{run_id}",
        gateway_id=gw_id,
        rate_limit_id=outputs["GatewayRateLimitId"],
        agentcore_control_client=boto3.client("bedrock-agentcore-control", region_name=region, config=cfg),
        agentcore_data_client=boto3.client("bedrock-agentcore", region_name=region, config=cfg),
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            negative_control_desc="Runaway 35-RPM loop throttled (429) and >$250 or starter-tier credit blocked by Cedar (-32002)",
            live_runner=_live_checks,
        )
    )
