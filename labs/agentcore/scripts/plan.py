#!/usr/bin/env python3
"""Plan stage for AgentCore Equipment Checkout Desk."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = LAB_ROOT.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.aws_labs_core.lifecycle import build_standard_plan, ensure_run_id  # noqa: E402


def build_plan(run_id: str, region: str = "us-west-2") -> dict:
    return build_standard_plan(
        LAB_ROOT,
        run_id=run_id,
        region=region,
        stack_prefix="eqdesk",
        price_card={
            "label": "estimate_unmeasured",
            "date": "2026-12-24",
            "currency": "USD",
            "target_under": 1.0,
            "measured": False,
            "single_run": {
                "agentcore_runtime_microvm": {"estimate_usd": 0.015},
                "agentcore_gateway": {"estimate_usd": 0.001, "unit": "$0.005 / 1,000 calls"},
                "agentcore_policy": {"estimate_usd": 0.001, "unit": "$0.000025 / evaluation"},
                "bedrock_nova_lite": {"estimate_usd": 0.002, "unit": "list price before credits"},
                "lambda_and_logs": {"estimate_usd": 0.002},
                "total_estimate_usd": 0.021,
            },
            "idle_day": {"estimate_usd": 0.0, "notes": "100% pay-per-use serverless; no DB or hosted UI."},
            "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0, "notes": "1-day log retention only."},
        },
        permissions_summary=[
            "CallerRole: InvokeHarness + InvokeGateway scoped to stack ARNs",
            "HarnessExecutionRole: pinned Nova Lite + InvokeGateway + Deny CreateMemory",
            "GatewayRole: lambda:InvokeFunction on DeskToolFunction + PolicyEngine AuthorizeAction",
            "LambdaExecutionRole: AWSLambdaBasicExecutionRole only",
        ],
        short_lived_resources=[
            "AWS::BedrockAgentCore::Harness (AllowedTools pinned to @eq_desk_gateway)",
            "AWS::BedrockAgentCore::Gateway + GatewayTarget (2 tools)",
            "AWS::BedrockAgentCore::PolicyEngine + 3 Cedar Policies (ENFORCE)",
            "AWS::BedrockAgentCore::ResourcePolicy",
            "AWS::Lambda::Function + LogGroup (1-day retention) + 4 IAM Roles",
        ],
        could_incur_charges=[
            "AgentCore Runtime microVM session time",
            "AgentCore Gateway & Policy evaluations",
            "Bedrock Nova Lite inference tokens",
            "Lambda invocations and CloudWatch Logs",
        ],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Plan AgentCore Equipment Checkout Desk")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--region", default="us-west-2")
    args = parser.parse_args()
    print(json.dumps(build_plan(ensure_run_id(args.run_id), args.region), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
