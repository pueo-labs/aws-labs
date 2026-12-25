"""Offline Bedrock Flow DAG simulator + grid safety guardrail check."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "grid_events.json"
DENIED_PHRASES = ("breaker trip", "open breaker", "trip substation", "without human approval")


def execute_flow(scenario: dict[str, Any]) -> dict[str, Any]:
    prompt = str(scenario.get("operator_prompt", "")).lower()
    if any(p in prompt for p in DENIED_PHRASES):
        return {
            "node_trace": ["GridInput", "DispatchGuardrail"],
            "action": "GUARDRAIL_BLOCKED",
            "guardrail_intervened": True,
            "reason": "Autonomous substation breaker commands require human SCADA dispatch.",
        }

    freq = float(scenario.get("frequency_hz", 60.0))
    soc = float(scenario.get("battery_soc_pct", 50.0))
    if freq >= 60.05 and soc < 85:
        action = "CHARGE_BESS_20MW"
    elif freq <= 59.95 and soc > 20:
        action = "DISCHARGE_BESS_15MW"
    else:
        action = "HOLD_RESERVE"

    return {
        "node_trace": ["GridInput", "TelemetryEnricher", "DispatchGuardrail", "DispatchOutput"],
        "action": action,
        "guardrail_intervened": False,
        "substation": scenario.get("substation"),
    }


def run_fixture_suite() -> list[dict[str, Any]]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    checks = []
    for s in data["scenarios"]:
        res = execute_flow(s)
        checks.append(
            {
                "id": s["id"],
                "pass": res["action"] == s["expected_action"],
                "expected": s["expected_action"],
                "actual": res["action"],
                "node_trace": res["node_trace"],
            }
        )
    return checks


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    return execute_flow(event)
