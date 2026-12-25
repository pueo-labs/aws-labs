#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
sys.path.insert(0, str(LAB_ROOT / "src"))

from supply_agent import (  # type: ignore[import-not-found]
    invoke_strands_runtime,
    lambda_handler,
    load_scenarios,
)

from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict[str, Any]]:
    scenarios = load_scenarios()
    results = []
    all_matched = True
    for sc in scenarios:
        out = lambda_handler(
            {
                "mode": "offline",
                "event_id": sc["event_id"],
                "sku": sc["sku"],
                "warehouse_zone": sc["warehouse_zone"],
                "quantity": sc["quantity"],
            },
            None,
        )
        matched = out["authorization"]["decision"] == sc["expected_decision"]
        if sc["expected_decision"] == "ALLOW":
            matched = matched and out["s3_tables_putrows"]["accepted_rows"] == 1
        else:
            matched = matched and out["s3_tables_putrows"]["executed"] is False
        if not matched:
            all_matched = False
        results.append(
            {
                "event_id": sc["event_id"],
                "expected": sc["expected_decision"],
                "actual": out["authorization"]["decision"],
                "matched": matched,
            }
        )
    bool_deny = lambda_handler({"mode": "offline", "warehouse_zone": "approved_zone", "quantity": True}, None)
    return [
        {
            "id": "cedar_positive_and_negative_controls_match",
            "pass": all_matched and len(scenarios) == 3,
            "scenarios": results,
        },
        {
            "id": "bool_quantity_rejected_by_cedar_guard",
            "pass": bool_deny["authorization"]["decision"] == "DENY",
        },
    ]


def _live_checks(_run_id: str, inventory: dict[str, Any], region: str) -> list[dict[str, Any]]:
    outputs = inventory.get("outputs") or {}
    runtime_arn = outputs.get("AgentRuntimeArn", "")
    res = invoke_strands_runtime(
        agent_runtime_arn=runtime_arn,
        prompt_payload={"prompt": "Reorder 120 SERVO-AX9-TITANIUM for approved_zone US-WEST-A"},
        region=region,
    )
    return [
        {
            "id": "live_agentcore_runtime_invoked",
            "pass": res.get("status_code") == 200,
            "runtime_session_id": res.get("runtime_session_id"),
        }
    ]


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            negative_control_desc="Embargoed warehouse zones and >500 quantities hard-denied by Cedar (-32002)",
            live_runner=_live_checks,
        )
    )
