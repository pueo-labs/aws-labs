#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
from shared.aws_labs_core.lab_cli import run_plan_cli

if __name__ == "__main__":
    raise SystemExit(
        run_plan_cli(
            LAB_ROOT,
            stack_prefix="gwrule",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.12,
                "measured": False,
                "single_run": {
                    "agentcore_gateway": {"estimate_usd": 0.002, "unit": "$0.005 per 1,000 tool invocations (GatewayRule + ConfigurationBundle $0 control plane)"},
                    "lambda_and_logs": {"estimate_usd": 0.001},
                    "total_estimate_usd": 0.003,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "GatewayRule, ConfigurationBundle, and OAuth2CredentialProvider carry $0 idle burn."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0},
            },
            permissions_summary=[
                "GatewayRole scoped strictly to PortfolioLambda InvokeFunction",
                "OAuth2CredentialProvider eliminates hardcoded third-party vendor tokens in Lambda code",
            ],
            short_lived_resources=[
                "AWS::BedrockAgentCore::Gateway + GatewayTarget + AWS::BedrockAgentCore::GatewayRule (priority + circuit breaker)",
                "AWS::BedrockAgentCore::ConfigurationBundle + AWS::BedrockAgentCore::OAuth2CredentialProvider",
                "AWS::Lambda::Function + AWS::Logs::LogGroup (7-day retention)",
            ],
            could_incur_charges=[
                "AgentCore Gateway tool invocations",
                "Lambda invocations & CloudWatch Logs",
            ],
        )
    )
