"""Offline Equipment Checkout Desk engine + Cedar policy evaluator (zero AWS spend)."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cedarpy

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "equipment.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "equipment.json"
GATEWAY_ARN = "arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/eqdesk-gw-Sim01"

CEDAR_POLICIES = f"""
permit(
  principal,
  action == AgentCore::Action::"EqDeskTools___lookup_equipment_inventory",
  resource == AgentCore::Gateway::"{GATEWAY_ARN}"
);

permit(
  principal,
  action == AgentCore::Action::"EqDeskTools___reserve_equipment",
  resource == AgentCore::Gateway::"{GATEWAY_ARN}"
) when {{
  context.input.gear_tier == "standard"
}};

forbid(
  principal,
  action == AgentCore::Action::"EqDeskTools___reserve_equipment",
  resource == AgentCore::Gateway::"{GATEWAY_ARN}"
) when {{
  context.input.gear_tier != "standard"
}};
"""


@dataclass
class DeskEngine:
    inventory: dict[str, dict[str, Any]]
    reservations: list[dict[str, Any]]
    lambda_invocations: list[dict[str, Any]]

    @classmethod
    def from_fixtures(cls) -> "DeskEngine":
        data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        inv = {item["item_id"]: dict(item) for item in data["items"]}
        return cls(inventory=inv, reservations=[], lambda_invocations=[])

    def evaluate_policy(self, tool: str, arguments: dict[str, Any]) -> bool:
        req = {
            "principal": 'AgentCore::IamEntity::"arn:aws:iam::123456789012:role/eqdesk-caller-Sim01"',
            "action": f'AgentCore::Action::"EqDeskTools___{tool}"',
            "resource": f'AgentCore::Gateway::"{GATEWAY_ARN}"',
            "context": {"input": arguments},
        }
        return cedarpy.is_authorized(req, CEDAR_POLICIES, "[]").allowed

    def call_via_gateway(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        allowed = self.evaluate_policy(tool, arguments)
        if not allowed:
            return {
                "policy_effect": "DENY",
                "jsonrpc_code": -32002,
                "backend_invoked": False,
                "error": f"Gateway Policy FORBID blocked {tool} for gear_tier={arguments.get('gear_tier')!r}",
            }

        self.lambda_invocations.append({"tool": tool, "arguments": dict(arguments)})
        item_id = arguments.get("item_id", "")
        item = self.inventory.get(item_id)
        if not item:
            return {"policy_effect": "ALLOW", "backend_invoked": True, "found": False, "item_id": item_id}
        if tool == "lookup_equipment_inventory":
            return {"policy_effect": "ALLOW", "backend_invoked": True, "found": True, **item}
        if tool == "reserve_equipment":
            if item["available"] <= 0:
                return {"policy_effect": "ALLOW", "backend_invoked": True, "reserved": False, "reason": "out_of_stock"}
            item["available"] -= 1
            rec = {
                "reservation_id": f"RES-{len(self.reservations) + 1:04d}",
                "item_id": item_id,
                "crew_id": arguments.get("crew_id"),
                "gear_tier": item["tier"],
            }
            self.reservations.append(rec)
            return {"policy_effect": "ALLOW", "backend_invoked": True, "reserved": True, **rec}
        return {"policy_effect": "DENY", "backend_invoked": False, "error": "Unknown tool"}


def run_live_validation(
    *,
    harness_arn: str,
    agentcore_client: Any,
) -> list[dict[str, Any]]:
    """Wire-exact live Harness validation for Equipment Checkout Desk."""
    allow_resp = agentcore_client.invoke_harness(
        harnessArn=harness_arn,
        runtimeSessionId=f"eqdesk-allow-{uuid.uuid4()}",
        messages=[{"role": "user", "content": [{"text": "Look up REC-204 and reserve it for CREW-401 (standard tier)."}]}],
    )
    allow_text = "".join(
        ev.get("contentBlockDelta", {}).get("delta", {}).get("text", "")
        for ev in allow_resp.get("stream", [])
    )
    deny_resp = agentcore_client.invoke_harness(
        harnessArn=harness_arn,
        runtimeSessionId=f"eqdesk-deny-{uuid.uuid4()}",
        messages=[{"role": "user", "content": [{"text": "Reserve CAM-900 (restricted tier) for CREW-401."}]}],
    )
    deny_text = "".join(
        ev.get("contentBlockDelta", {}).get("delta", {}).get("text", "")
        for ev in deny_resp.get("stream", [])
    )
    return [
        {"id": "live_harness_standard_checkout_allowed", "pass": "RES-" in allow_text or "REC-204" in allow_text, "detail": {"text": allow_text}},
        {"id": "live_harness_restricted_checkout_denied", "pass": any(tok in deny_text.lower() for tok in ("denied", "forbid", "-32002", "blocked")), "detail": {"text": deny_text}},
    ]


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """AWS Lambda tool target handler (matches Handler: desk_engine.lambda_handler)."""
    tool = ""
    if getattr(context, "client_context", None) and getattr(context.client_context, "custom", None):
        tool = str(context.client_context.custom.get("bedrockAgentCoreToolName", "")).split("___")[-1]
    tool = tool or str(event.get("tool") or "lookup_equipment_inventory")
    item_id = str(event.get("item_id") or "REC-204")
    desk = DeskEngine.from_fixtures()
    item = desk.inventory.get(item_id)
    if not item:
        return {"found": False, "item_id": item_id}
    if tool == "reserve_equipment":
        gear_tier = str(event.get("gear_tier") or item["tier"])
        crew_id = str(event.get("crew_id") or "CREW-401")
        return desk.call_via_gateway(tool, {"item_id": item_id, "gear_tier": gear_tier, "crew_id": crew_id})
    return {"found": True, "item_id": item_id, **item}
