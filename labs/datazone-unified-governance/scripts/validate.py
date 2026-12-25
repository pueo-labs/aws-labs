#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
sys.path.insert(0, str(LAB_ROOT / "src"))

from mesh_governor import lambda_handler, run_live_validation  # type: ignore[import-not-found]

from shared.aws_labs_core.aws_client import default_boto_config
from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict[str, Any]]:
    res = lambda_handler({"mode": "offline"}, None)
    return [
        {
            "id": "positive_approved_deidentified_data_product_granted",
            "pass": res["granted_count"] == 1,
            "granted_count": res["granted_count"],
        },
        {
            "id": "negative_unapproved_shadow_agent_and_raw_pii_denied",
            "pass": res["denied_count"] == 2,
            "denied_count": res["denied_count"],
        },
    ]


def _live_checks(_run_id: str, inventory: dict[str, Any], region: str) -> list[dict[str, Any]]:
    outputs = inventory.get("outputs") or {}
    cfg = default_boto_config()
    return run_live_validation(
        domain_id=outputs["DomainId"],
        project_id=outputs["ProjectId"],
        datazone_client=boto3.client("datazone", region_name=region, config=cfg),
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            negative_control_desc="Unapproved shadow agent and raw restricted PII table denied subscription grant",
            live_runner=_live_checks,
        )
    )
