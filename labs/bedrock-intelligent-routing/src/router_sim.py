"""Cost-aware prompt routing simulator comparing all-Pro baseline vs dynamic Nova routing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "tickets.json"


def _token_cost(model_cfg: dict[str, Any], in_tok: int, out_tok: int) -> float:
    return (in_tok / 1_000_000) * float(model_cfg["input_per_1m_usd"]) + (
        out_tok / 1_000_000
    ) * float(model_cfg["output_per_1m_usd"])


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
