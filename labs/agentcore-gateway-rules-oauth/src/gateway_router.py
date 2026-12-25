"""Real AgentCore GatewayRule + ConfigurationBundle + OAuth2CredentialProvider simulator & validator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "routing_cases.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "routing_cases.json"

MAX_SINGLE_TRADE_USD = 25_000


def evaluate_gateway_rule(req: dict[str, Any]) -> dict[str, Any]:
    path = str(req.get("advisor_path") or "")
    has_oauth = bool(req.get("oauth_token_present", False))
    healthy = bool(req.get("primary_healthy", True))
    trade_usd = float(req.get("trade_usd", 0.0))

    if not path.startswith("/wealth/"):
        return {
            "case_id": req.get("case_id", "AD_HOC"),
            "status": "BLOCKED_NO_MATCHING_GATEWAY_RULE",
            "routed": False,
            "reason": f"Path '{path}' does not match /wealth/* GatewayRule.",
        }
    if not has_oauth:
        return {
            "case_id": req.get("case_id", "AD_HOC"),
            "status": "DENIED_OAUTH_CONSENT_REQUIRED",
            "routed": False,
            "reason": "OAuth2CredentialProvider 3LO token required; static credentials forbidden.",
        }
    if trade_usd > MAX_SINGLE_TRADE_USD:
        return {
            "case_id": req.get("case_id", "AD_HOC"),
            "status": "BLOCKED_BY_CONFIG_BUNDLE_LIMIT",
            "routed": False,
            "reason": f"Trade ${trade_usd} exceeds ConfigurationBundle cap (${MAX_SINGLE_TRADE_USD}).",
        }
    if not healthy:
        return {
            "case_id": req.get("case_id", "AD_HOC"),
            "status": "REROUTED_VIA_CIRCUIT_BREAKER_FALLBACK",
            "routed": True,
            "target": "FallbackTarget",
        }
    return {
        "case_id": req.get("case_id", "AD_HOC"),
        "status": "ROUTED_TO_PRIMARY_TARGET",
        "routed": True,
        "target": "PrimaryPortfolioTarget",
    }


def run_live_validation(
    *,
    gateway_id: str,
    rule_id: str,
    bundle_id: str,
    oauth_name: str,
    agentcore_control_client: Any,
) -> list[dict[str, Any]]:
    """Wire-exact live validation against GatewayRule, ConfigurationBundle, and OAuth2CredentialProvider."""
    rule = agentcore_control_client.get_gateway_rule(gatewayIdentifier=gateway_id, ruleId=rule_id)
    bundle = agentcore_control_client.get_configuration_bundle(bundleId=bundle_id)
    oauth = agentcore_control_client.get_oauth2_credential_provider(name=oauth_name)
    return [
        {
            "id": "live_gateway_rule_active",
            "pass": rule.get("status") == "ACTIVE" and int(rule.get("priority", 0)) == 10,
            "detail": {"ruleId": rule_id, "status": rule.get("status")},
        },
        {
            "id": "live_config_bundle_and_oauth_provider_ready",
            "pass": bool(bundle.get("bundleArn")) and bool(oauth.get("credentialProviderArn")),
        },
    ]


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    if "advisor_path" in event:
        return {"mode": "offline_gateway_rule", **evaluate_gateway_rule(event)}
    cases = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    results = [evaluate_gateway_rule(c) for c in cases]
    return {
        "mode": "offline_gateway_rule",
        "total_cases": len(results),
        "routed_count": sum(1 for r in results if r["routed"]),
        "blocked_count": sum(1 for r in results if not r["routed"]),
        "results": results,
    }
