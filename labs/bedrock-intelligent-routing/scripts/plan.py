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
            stack_prefix="prtr",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.08,
                "measured": False,
                "single_run": {
                    "bedrock_routed_nova_inference": {"estimate_usd": 0.008},
                    "total_estimate_usd": 0.008,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "Prompt, PromptRouter, and ApplicationInferenceProfile have $0 idle cost."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0},
            },
            permissions_summary=["Operator IAM permissions to invoke SupportPromptRouter and TenantCostAttributionProfile"],
            short_lived_resources=[
                "AWS::Bedrock::Prompt + PromptVersion",
                "AWS::Bedrock::IntelligentPromptRouter (Nova Lite + Nova Pro)",
                "AWS::Bedrock::ApplicationInferenceProfile (per-tenant cost tags)",
            ],
            could_incur_charges=["Bedrock foundation model tokens routed by PromptRouter"],
        )
    )
