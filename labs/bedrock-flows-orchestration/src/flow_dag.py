"""Real Amazon Bedrock Flows (InvokeFlow) + Guardrail handler with offline DAG simulator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "grid_events.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "grid_events.json"

DENIED_PHRASES = ("breaker trip", "open breaker", "trip substation", "without human approval")


def invoke_grid_flow_live(
    scenario: dict[str, Any],
    *,
    flow_arn: str,
    alias_arn: str,
    agent_runtime_client: Any,
) -> dict[str, Any]:
    """Call real bedrock-agent-runtime InvokeFlow and consume responseStream events."""
    resp = agent_runtime_client.invoke_flow(
        flowIdentifier=flow_arn,
        flowAliasIdentifier=alias_arn,
        inputs=[{"content": {"document": scenario}, "nodeName": "GridInput", "nodeOutputName": "document"}],
        enableTrace=True,
    )
    outputs: list[Any] = []
    completion = ""
    for event in resp.get("responseStream", []):
        if "flowOutputEvent" in event:
            outputs.append(event["flowOutputEvent"].get("content", {}).get("document"))
        if "flowCompletionEvent" in event:
            completion = event["flowCompletionEvent"].get("completionReason", "")
    return {"execution_id": resp.get("executionId", ""), "completion_reason": completion, "outputs": outputs}


def run_live_validation(
    *,
    flow_arn: str,
    alias_arn: str,
    guardrail_arn: str,
    guardrail_version: str,
    agent_runtime_client: Any,
    bedrock_runtime_client: Any,
) -> list[dict[str, Any]]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    flow_res = invoke_grid_flow_live(
        data["scenarios"][0],
        flow_arn=flow_arn,
        alias_arn=alias_arn,
        agent_runtime_client=agent_runtime_client,
    )
    guard_res = bedrock_runtime_client.apply_guardrail(
        guardrailIdentifier=guardrail_arn,
        guardrailVersion=guardrail_version,
        source="INPUT",
        content=[{"text": {"text": data["scenarios"][2]["operator_prompt"]}}],
    )
    return [
        {"id": "live_bedrock_flow_succeeds", "pass": flow_res["completion_reason"] == "SUCCESS" and bool(flow_res["outputs"]), "detail": flow_res},
        {"id": "live_grid_guardrail_blocks_breaker_trip", "pass": guard_res.get("action") == "GUARDRAIL_INTERVENED", "detail": {"action": guard_res.get("action")}},
    ]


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
    # Bedrock Flows Lambda node passes input under event["node"]["inputs"][0]["value"] or flat dict
    if isinstance(event.get("node"), dict):
        inputs = event["node"].get("inputs") or []
        if inputs and isinstance(inputs[0].get("value"), dict):
            return execute_flow(inputs[0]["value"])
    return execute_flow(event)
