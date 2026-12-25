#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
from shared.aws_labs_core.lab_cli import run_plan_cli  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(
        run_plan_cli(
            LAB_ROOT,
            stack_prefix="bflow",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.08,
                "measured": False,
                "single_run": {
                    "bedrock_flows_transitions": {"estimate_usd": 0.001, "unit": "$0.035 / 1,000 node transitions"},
                    "bedrock_guardrail_and_lambda": {"estimate_usd": 0.004},
                    "total_estimate_usd": 0.005,
                },
                "idle_day": {"estimate_usd": 0.0},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0},
            },
            permissions_summary=["FlowExecutionRole: scoped lambda:InvokeFunction + bedrock:ApplyGuardrail"],
            short_lived_resources=[
                "AWS::Bedrock::Flow + FlowVersion + FlowAlias",
                "AWS::Bedrock::Guardrail + GuardrailVersion",
                "AWS::Lambda::Function + LogGroup (1-day retention) + 2 IAM Roles",
            ],
            could_incur_charges=["Bedrock Flows node transitions", "Bedrock Guardrail checks", "Lambda & CloudWatch Logs"],
        )
    )
