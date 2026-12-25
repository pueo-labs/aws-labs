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
            stack_prefix="arpol",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.10,
                "measured": False,
                "single_run": {
                    "bedrock_automated_reasoning_checks": {"estimate_usd": 0.006},
                    "lambda_and_logs": {"estimate_usd": 0.002},
                    "total_estimate_usd": 0.008,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "Policies and Guardrails incur zero idle charges."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0},
            },
            permissions_summary=["VerifierRole: bedrock:ApplyGuardrail scoped strictly to UnderwritingGuardrail ARN"],
            short_lived_resources=[
                "AWS::Bedrock::AutomatedReasoningPolicy + AutomatedReasoningPolicyVersion",
                "AWS::Bedrock::Guardrail + GuardrailVersion",
                "AWS::Lambda::Function + LogGroup (1-day retention) + IAM Role",
            ],
            could_incur_charges=["Bedrock Guardrail Automated Reasoning checks", "Lambda & CloudWatch Logs"],
        )
    )
