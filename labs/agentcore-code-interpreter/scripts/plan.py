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
            stack_prefix="acci",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.10,
                "measured": False,
                "single_run": {
                    "agentcore_code_interpreter_session": {"estimate_usd": 0.012},
                    "agentcore_code_based_evaluator_lambda": {"estimate_usd": 0.003},
                    "total_estimate_usd": 0.015,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "On-demand Evaluator only; continuous evaluations disabled."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0},
            },
            permissions_summary=[
                "CodeInterpreterRole: logs only; SANDBOX network mode blocks public egress",
                "EvaluatorLambdaRole: AWSLambdaBasicExecutionRole only",
            ],
            short_lived_resources=[
                "AWS::BedrockAgentCore::CodeInterpreterCustom (NetworkMode: SANDBOX)",
                "AWS::BedrockAgentCore::Evaluator (CodeBased LambdaConfig, Level: TRACE)",
                "AWS::Lambda::Function + LogGroup (1-day retention) + 2 IAM Roles",
            ],
            could_incur_charges=["AgentCore Code Interpreter microVM session time", "AgentCore Evaluator invocations", "Lambda & Logs"],
        )
    )
