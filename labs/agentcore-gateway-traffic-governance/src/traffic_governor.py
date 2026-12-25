"""Real AgentCore GatewayRateLimit + WorkloadIdentity + Cedar Policy governor & offline simulator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "credit_requests.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "credit_requests.json"

MAX_RPM = 30
MAX_TPM = 60_000
MAX_CREDIT_USD = 250


def evaluate_cedar_credit_policy(tenant_tier: Any, credit_usd: Any) -> dict[str, Any]:
    """Exact Python mirror of inline CFN Cedar PermitCreditPolicy / ForbidCreditPolicy."""
    if isinstance(credit_usd, bool) or not isinstance(credit_usd, int):
        return {"decision": "DENY", "jsonrpc_code": -32002, "reason": "credit_usd must be strict integer"}
    if not isinstance(tenant_tier, str) or tenant_tier != "enterprise":
        return {"decision": "DENY", "jsonrpc_code": -32002, "reason": "tenant_tier must be 'enterprise'"}
    if credit_usd < 1 or credit_usd > MAX_CREDIT_USD:
        return {"decision": "DENY", "jsonrpc_code": -32002, "reason": f"credit_usd must be in [1, {MAX_CREDIT_USD}]"}
    return {"decision": "ALLOW", "jsonrpc_code": 0, "reason": "PermitCreditPolicy matched"}


def evaluate_gateway_request(req: dict[str, Any]) -> dict[str, Any]:
    """Evaluate GatewayRateLimit (RPM/TPM) first, then Cedar Policy ENFORCE."""
    rpm = int(req.get("requests_in_window", 1))
    tpm = int(req.get("tokens_in_window", 500))
    if rpm > MAX_RPM or tpm > MAX_TPM:
        return {
            "case_id": req.get("case_id", "AD_HOC"),
            "status": "THROTTLED_GATEWAY_RATE_LIMIT",
            "http_status": 429,
            "backend_invoked": False,
            "reason": f"Exceeded GatewayRateLimit ({rpm}/{MAX_RPM} RPM, {tpm}/{MAX_TPM} TPM)",
        }
    cedar = evaluate_cedar_credit_policy(req.get("tenant_tier"), req.get("credit_usd"))
    if cedar["decision"] != "ALLOW":
        return {
            "case_id": req.get("case_id", "AD_HOC"),
            "status": "DENIED_BY_CEDAR_POLICY",
            "http_status": 403,
            "jsonrpc_code": -32002,
            "backend_invoked": False,
            "reason": cedar["reason"],
        }
    return {
        "case_id": req.get("case_id", "AD_HOC"),
        "status": "ALLOWED_AND_CREDITED",
        "http_status": 200,
        "backend_invoked": True,
        "credit_usd": req["credit_usd"],
    }


def run_live_validation(
    *,
    workload_name: str,
    gateway_id: str,
    rate_limit_id: str,
    agentcore_control_client: Any,
    agentcore_data_client: Any,
) -> list[dict[str, Any]]:
    """Wire-exact live validation against AgentCore GatewayRateLimit + WorkloadIdentity."""
    rl = agentcore_control_client.get_gateway_rate_limit(
        gatewayIdentifier=gateway_id,
        rateLimitId=rate_limit_id,
    )
    tok = agentcore_data_client.get_workload_access_token(workloadName=workload_name)
    return [
        {
            "id": "live_gateway_rate_limit_active",
            "pass": rl.get("status") == "ACTIVE" and "toolName" in (rl.get("dimensionKeys") or []),
            "detail": {"status": rl.get("status"), "dimensionKeys": rl.get("dimensionKeys")},
        },
        {
            "id": "live_workload_identity_access_token_minted",
            "pass": bool(tok.get("workloadAccessToken")),
        },
    ]


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    if "tenant_tier" in event and "credit_usd" in event:
        return {"mode": "offline_gateway_governor", **evaluate_gateway_request(event)}
    cases = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    results = [evaluate_gateway_request(c) for c in cases]
    return {
        "mode": "offline_gateway_governor",
        "total_cases": len(results),
        "allowed_count": sum(1 for r in results if r["status"] == "ALLOWED_AND_CREDITED"),
        "throttled_count": sum(1 for r in results if r["status"] == "THROTTLED_GATEWAY_RATE_LIMIT"),
        "cedar_denied_count": sum(1 for r in results if r["status"] == "DENIED_BY_CEDAR_POLICY"),
        "results": results,
    }
