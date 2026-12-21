"""AWS Lambda entrypoint for the synthetic Member Operations tool target.

AgentCore Gateway Lambda targets invoke the function with a tool name and
arguments. This handler accepts several common envelope shapes so local tests
and the live Gateway path stay aligned.
"""

from __future__ import annotations

import json
from typing import Any

try:
    from tools import MemberOpsBackend  # Lambda zip (flat layout)
except ImportError:  # pragma: no cover - package import for local tests
    from .tools import MemberOpsBackend

# Module-level backend so a warm Lambda keeps draft state for one sandbox run.
# Destroy tears down the function; there is no durable database.
_BACKEND = MemberOpsBackend()


def _extract_tool_call(event: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if "toolName" in event or "tool_name" in event:
        name = event.get("toolName") or event.get("tool_name")
        args = event.get("arguments") or event.get("toolArguments") or {}
        return str(name), dict(args)

    if "name" in event and isinstance(event.get("arguments", {}), dict):
        return str(event["name"]), dict(event.get("arguments") or {})

    # MCP tools/call style nested under params
    params = event.get("params") or {}
    if "name" in params:
        raw_name = str(params["name"])
        # Gateway may prefix TargetName___tool
        tool_name = raw_name.split("___")[-1] if "___" in raw_name else raw_name
        return tool_name, dict(params.get("arguments") or {})

    body = event.get("body")
    if isinstance(body, str):
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = {}
        if isinstance(parsed, dict):
            return _extract_tool_call(parsed)

    raise ValueError("unable_to_parse_tool_call")


def reset_backend_for_tests() -> MemberOpsBackend:
    global _BACKEND
    _BACKEND = MemberOpsBackend()
    return _BACKEND


def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    try:
        tool_name, arguments = _extract_tool_call(event if isinstance(event, dict) else {})
    except ValueError as exc:
        return {
            "statusCode": 400,
            "body": json.dumps({"ok": False, "error": str(exc)}),
        }

    result = _BACKEND.invoke(tool_name, arguments)
    status = 200 if result.get("ok", True) or result.get("policy", {}).get("effect") == "DENY" else 400
    # Gateway Lambda targets typically expect the tool result object.
    # Return both raw result and an HTTP-ish envelope for local testing.
    if event.get("httpMethod") or event.get("requestContext"):
        return {"statusCode": status, "body": json.dumps(result)}
    return result


# Allow `python -m handler` style local smoke without AWS.
if __name__ == "__main__":
    demo = lambda_handler(
        {
            "name": "check_membership_eligibility",
            "arguments": {"applicant_id": "APP-1001"},
        }
    )
    print(json.dumps(demo, indent=2))
