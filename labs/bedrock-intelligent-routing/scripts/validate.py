#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
for p in (str(LAB_ROOT), str(LAB_ROOT.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.router_sim import evaluate_routing  # noqa: E402

from shared.aws_labs_core.lab_cli import run_validate_cli  # noqa: E402


def _offline_checks(_run_id: str) -> list[dict]:
    normal = evaluate_routing(complexity_threshold=0.65)
    # Negative control: overly aggressive threshold misroutes complex tickets to Lite
    bad_thresh = evaluate_routing(complexity_threshold=0.99)
    return [
        {"id": "positive_dynamic_routing_saves_cost_zero_misroutes", "pass": normal["misroutes"] == 0 and normal["savings_pct"] > 15.0, "detail": normal},
        {"id": "negative_overly_high_threshold_detects_misroutes", "pass": bad_thresh["misroutes"] >= 2},
    ]


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            negative_control_desc="Overly aggressive quality-difference threshold triggers measurable complex-ticket misroutes",
        )
    )
