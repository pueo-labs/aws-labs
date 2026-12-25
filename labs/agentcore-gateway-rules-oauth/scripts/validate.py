#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
sys.path.insert(0, str(LAB_ROOT / "src"))

from gateway_router import lambda_handler, run_live_validation  # type: ignore[import-not-found]

from shared.aws_labs_core.aws_client import default_boto_config
from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict[str, Any]]:
    res = lambda_handler({"mode": "offline"}, None)
    return [
        {
            "id": "positive_wealth_path_routed_and_circuit_breaker_fails_over",
            "pass": res["routed_count"] == 2,
            "routed_count": res["routed_count"],
        },
        {
            "id": "negative_missing_oauth_and_admin_path_blocked",
            "pass": res["blocked_count"] == 2,
            "blocked_count": res["blocked_count"],
        },
    ]


def _live_checks(run_id: str, inventory: dict[str, Any], region: str) -> list[dict[str, Any]]:
    outputs = inventory.get("outputs") or {}
    cfg = default_boto_config()
    gw_id = outputs["GatewayArn"].rsplit("/", 1)[-1]
    return run_live_validation(
        gateway_id=gw_id,
        rule_id=outputs["GatewayRuleId"],
        bundle_id=outputs["ConfigBundleId"],
        oauth_name=f"veridian-custodian-oauth-{run_id}",
        agentcore_control_client=boto3.client("bedrock-agentcore-control", region_name=region, config=cfg),
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            negative_control_desc="Unmatched /admin/secrets path and missing OAuth2 consent blocked before Lambda target",
            live_runner=_live_checks,
        )
    )
