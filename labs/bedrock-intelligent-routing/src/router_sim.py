"""Real Bedrock IntelligentPromptRouter + ApplicationInferenceProfile client & cost simulator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "tickets.json"


def _token_cost(model_cfg: dict[str, Any], in_tok: int, out_tok: int) -> float:
    return (in_tok / 1_000_000) * float(model_cfg["input_per_1m_usd"]) + (
        out_tok / 1_000_000
    ) * float(model_cfg["output_per_1m_usd"])


def invoke_routed_prompt_live(
    ticket_text: str,
    *,
    target_arn: str,
    bedrock_client: Any,
    max_tokens: int = 256,
) -> dict[str, Any]:
    """Call real bedrock-runtime Converse using an IntelligentPromptRouter or ApplicationInferenceProfile ARN."""
    resp = bedrock_client.converse(
        modelId=target_arn,
        messages=[{"role": "user", "content": [{"text": ticket_text}]}],
        inferenceConfig={"maxTokens": max_tokens, "temperature": 0.0},
    )
    msg_blocks = (resp.get("output") or {}).get("message", {}).get("content", [])
    text = "".join(b.get("text", "") for b in msg_blocks if isinstance(b, dict))
    usage = resp.get("usage") or {}
    invoked_model = ((resp.get("trace") or {}).get("promptRouter") or {}).get("invokedModelId", target_arn)
    return {
        "invoked_model_id": invoked_model,
        "text": text,
        "input_tokens": int(usage.get("inputTokens", 0)),
        "output_tokens": int(usage.get("outputTokens", 0)),
        "stop_reason": resp.get("stopReason", ""),
    }


def run_live_validation(
    *,
    prompt_router_arn: str,
    inference_profile_arn: str,
    bedrock_client: Any,
) -> list[dict[str, Any]]:
    simple = invoke_routed_prompt_live(
        "How do I reset my synthetic API key?",
        target_arn=prompt_router_arn,
        bedrock_client=bedrock_client,
    )
    complex_tkt = invoke_routed_prompt_live(
        "Analyze cascading TLS handshake failures across three multi-region shards with intermittent clock skew.",
        target_arn=prompt_router_arn,
        bedrock_client=bedrock_client,
    )
    attributed = invoke_routed_prompt_live(
        "Classify ticket: invoice PDF download returned 404.",
        target_arn=inference_profile_arn,
        bedrock_client=bedrock_client,
    )
    return [
        {"id": "live_router_simple_prompt_uses_nova_lite", "pass": "nova-lite" in simple["invoked_model_id"] and bool(simple["text"]), "detail": simple},
        {"id": "live_router_complex_prompt_escalates_to_nova_pro", "pass": "nova-pro" in complex_tkt["invoked_model_id"] and bool(complex_tkt["text"]), "detail": complex_tkt},
        {"id": "live_application_inference_profile_invoked", "pass": bool(attributed["text"]) and attributed["input_tokens"] > 0, "detail": attributed},
    ]


def evaluate_routing(*, complexity_threshold: float = 0.65) -> dict[str, Any]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    models = data["models"]
    lite_id = "amazon.nova-lite-v1:0"
    pro_id = "amazon.nova-pro-v1:0"

    routed_cost = 0.0
    all_pro_cost = 0.0
    decisions = []
    misroutes = 0

    for t in data["tickets"]:
        chosen = pro_id if float(t["complexity_score"]) >= complexity_threshold else lite_id
        c_routed = _token_cost(models[chosen], t["input_tokens"], t["output_tokens"])
        c_pro = _token_cost(models[pro_id], t["input_tokens"], t["output_tokens"])
        routed_cost += c_routed
        all_pro_cost += c_pro
        if chosen != t["expected_model"]:
            misroutes += 1
        decisions.append({"id": t["id"], "chosen_model": chosen, "expected_model": t["expected_model"]})

    savings_pct = round(((all_pro_cost - routed_cost) / all_pro_cost) * 100, 2) if all_pro_cost else 0.0
    return {
        "routed_cost_usd": round(routed_cost, 6),
        "all_pro_cost_usd": round(all_pro_cost, 6),
        "savings_pct": savings_pct,
        "misroutes": misroutes,
        "decisions": decisions,
    }
