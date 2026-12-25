"""Real AgentCore BrowserCustom + Evaluator + OnlineEvaluationConfig handler & offline rubric."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "fare_checks.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "fare_checks.json"

ALLOWED_DOMAINS = {"fares.halcyon-synthetic.example", "partners.halcyon-synthetic.example"}


def score_browser_audit(record: dict[str, Any]) -> dict[str, Any]:
    """Deterministic CodeBased Evaluator rubric checking allowlisted domain, signing, and zero hidden fees."""
    domain = str(record.get("supplier_domain") or "").lower().strip()
    signed = bool(record.get("web_bot_auth_signed", False))
    adv = float(record.get("advertised_total_usd", 0.0))
    chk = float(record.get("checkout_total_usd", 0.0))
    hidden = float(record.get("hidden_fee_usd", max(0.0, chk - adv)))

    violations: list[str] = []
    if domain not in ALLOWED_DOMAINS:
        violations.append(f"Unapproved supplier domain '{domain}'")
    if not signed:
        violations.append("Web Bot Auth BrowserSigning missing")
    if hidden > 0.0 or chk > adv + 0.01:
        violations.append(f"Hidden drip fee detected (+${round(max(hidden, chk - adv), 2)})")

    passed = len(violations) == 0
    return {
        "case_id": record.get("case_id", "AD_HOC"),
        "score": 1.0 if passed else 0.0,
        "passed": passed,
        "violations": violations,
    }


def run_live_validation(
    *,
    browser_id: str,
    evaluator_id: str,
    agentcore_client: Any,
) -> list[dict[str, Any]]:
    """Wire-exact live AgentCore Browser session (always stopped in finally) + Evaluator."""
    started = agentcore_client.start_browser_session(
        browserIdentifier=browser_id,
        name="halcyon-fare-audit",
        sessionTimeoutSeconds=120,
    )
    session_id = started["sessionId"]
    try:
        info = agentcore_client.get_browser_session(
            browserIdentifier=browser_id,
            sessionId=session_id,
        )
    finally:
        agentcore_client.stop_browser_session(
            browserIdentifier=browser_id,
            sessionId=session_id,
        )

    ev_pass = agentcore_client.evaluate(
        evaluatorId=evaluator_id,
        evaluationInput={"sessionSpans": [{"fare_check": {"supplier_domain": "fares.halcyon-synthetic.example", "hidden_fee_usd": 0.0}}]},
    )
    ev_fail = agentcore_client.evaluate(
        evaluatorId=evaluator_id,
        evaluationInput={"sessionSpans": [{"fare_check": {"supplier_domain": "untrusted-redirect.invalid", "hidden_fee_usd": 74.0}}]},
    )
    p_scores = [r.get("value", 0.0) for r in ev_pass.get("evaluationResults", [])]
    f_scores = [r.get("value", 1.0) for r in ev_fail.get("evaluationResults", [])]
    return [
        {
            "id": "live_agentcore_browser_session_started_and_stopped",
            "pass": info.get("status") in {"READY", "ACTIVE"} and bool(session_id),
            "detail": {"session_id": session_id, "status": info.get("status")},
        },
        {
            "id": "live_agentcore_online_evaluator_positive_and_negative",
            "pass": p_scores == [1.0] and f_scores == [0.0],
        },
    ]


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    if isinstance(event.get("fare_check"), dict):
        return {"mode": "offline_browser_rubric", **score_browser_audit(event["fare_check"])}
    fixtures = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    results = [score_browser_audit(r) for r in fixtures]
    return {
        "mode": "offline_browser_rubric" if not os.environ.get("BROWSER_ID") or event.get("mode") == "offline" else "aws_rubric",
        "total_cases": len(results),
        "passed_count": sum(1 for r in results if r["passed"]),
        "failed_count": sum(1 for r in results if not r["passed"]),
        "results": results,
    }
