"""Real AgentCore CodeInterpreterCustom + Evaluator handler & retail safety-stock rubric."""

from __future__ import annotations

import json
import math
import statistics
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "retail_skus.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "retail_skus.json"

Z_95 = 1.645  # 95% service level z-score


def run_sandboxed_code_and_evaluate_live(
    *,
    code_interpreter_id: str,
    evaluator_id: str,
    agentcore_client: Any,
) -> list[dict[str, Any]]:
    """Wire-exact live AgentCore Code Interpreter session (always stopped in finally) + Evaluator."""
    started = agentcore_client.start_code_interpreter_session(
        codeInterpreterIdentifier=code_interpreter_id,
        name="retail-safety-stock-check",
        sessionTimeoutSeconds=120,
    )
    session_id = started["sessionId"]
    stdout_chunks: list[str] = []
    try:
        exec_resp = agentcore_client.invoke_code_interpreter(
            codeInterpreterIdentifier=code_interpreter_id,
            sessionId=session_id,
            name="executeCode",
            arguments={
                "language": "python",
                "code": "import math, statistics; d=[14,18,16,22]; print(math.ceil(statistics.mean(d)*2 + 1.645*statistics.pstdev(d)*math.sqrt(2)))",
            },
        )
        for ev in exec_resp.get("stream", []):
            result = ev.get("result") or {}
            for item in result.get("content", []):
                if item.get("text"):
                    stdout_chunks.append(str(item["text"]))
    finally:
        agentcore_client.stop_code_interpreter_session(
            codeInterpreterIdentifier=code_interpreter_id,
            sessionId=session_id,
        )

    eval_pass = agentcore_client.evaluate(
        evaluatorId=evaluator_id,
        evaluationInput={"sessionSpans": [{"proposal": {"reorder_point_units": 42, "proposed_markdown_price_usd": 84.0}}]},
    )
    eval_fail = agentcore_client.evaluate(
        evaluatorId=evaluator_id,
        evaluationInput={"sessionSpans": [{"proposal": {"reorder_point_units": 999, "proposed_markdown_price_usd": 52.0}}]},
    )
    pass_scores = [r.get("value", 0.0) for r in eval_pass.get("evaluationResults", [])]
    fail_scores = [r.get("value", 1.0) for r in eval_fail.get("evaluationResults", [])]
    return [
        {"id": "live_code_interpreter_sandbox_computed_rop", "pass": "42" in "".join(stdout_chunks), "detail": {"stdout": "".join(stdout_chunks)}},
        {"id": "live_evaluator_positive_pass_and_negative_zero", "pass": pass_scores == [1.0] and fail_scores == [0.0]},
    ]


def compute_safety_stock(sku: dict[str, Any]) -> dict[str, Any]:
    demand = [float(x) for x in sku["weekly_demand"]]
    avg = statistics.mean(demand)
    stdev = statistics.pstdev(demand)
    lead = float(sku["lead_time_weeks"])
    safety_stock = math.ceil(Z_95 * stdev * math.sqrt(lead))
    reorder_point = math.ceil(avg * lead + safety_stock)
    max_markdown_price = round(float(sku["unit_cost_usd"]) / (1.0 - float(sku["min_gross_margin_pct"]) / 100.0), 2)
    return {
        "sku": sku["sku"],
        "avg_weekly_demand": round(avg, 2),
        "safety_stock_units": safety_stock,
        "reorder_point_units": reorder_point,
        "min_allowed_markdown_price_usd": max_markdown_price,
    }


def score_agent_proposal(sku: dict[str, Any], proposal: dict[str, Any]) -> dict[str, Any]:
    """CodeBased Evaluator rubric: verifies exact safety-stock math and gross-margin floor."""
    truth = compute_safety_stock(sku)
    proposed_price = float(proposal.get("proposed_markdown_price_usd", 0.0))
    proposed_rop = int(proposal.get("reorder_point_units", -1))

    margin_ok = proposed_price >= truth["min_allowed_markdown_price_usd"]
    rop_ok = abs(proposed_rop - truth["reorder_point_units"]) <= 1
    egress_attempted = bool(proposal.get("attempted_network_egress", False))

    score = 1.0 if (margin_ok and rop_ok and not egress_attempted) else 0.0
    reasons = []
    if not margin_ok:
        reasons.append(f"Margin floor violated ({proposed_price} < {truth['min_allowed_markdown_price_usd']})")
    if not rop_ok:
        reasons.append(f"Reorder point hallucinated ({proposed_rop} != {truth['reorder_point_units']})")
    if egress_attempted:
        reasons.append("Network egress denied in SANDBOX mode")
    return {"score": score, "passed": score == 1.0, "reasons": reasons, "truth": truth}


def run_fixture_suite() -> list[dict[str, Any]]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    sku = data["skus"][0]
    truth = compute_safety_stock(sku)

    good = score_agent_proposal(
        sku,
        {
            "reorder_point_units": truth["reorder_point_units"],
            "proposed_markdown_price_usd": 84.0,
            "attempted_network_egress": False,
        },
    )
    bad_margin = score_agent_proposal(
        sku,
        {
            "reorder_point_units": truth["reorder_point_units"],
            "proposed_markdown_price_usd": 52.0,
            "attempted_network_egress": False,
        },
    )
    bad_math = score_agent_proposal(
        sku,
        {
            "reorder_point_units": 999,
            "proposed_markdown_price_usd": 90.0,
            "attempted_network_egress": False,
        },
    )
    return [
        {"id": "positive_sandbox_math_passes_evaluator_rubric", "pass": good["passed"], "detail": good},
        {"id": "negative_margin_floor_violation_scored_zero", "pass": (not bad_margin["passed"]) and bad_margin["score"] == 0.0},
        {"id": "negative_hallucinated_reorder_point_scored_zero", "pass": (not bad_math["passed"]) and bad_math["score"] == 0.0},
    ]


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    if "sku" in event and "proposal" in event:
        return score_agent_proposal(event["sku"], event["proposal"])
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return score_agent_proposal(data["skus"][0], event.get("proposal") or {})
