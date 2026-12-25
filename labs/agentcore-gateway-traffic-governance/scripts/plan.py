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
            stack_prefix="gwgov",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.14,
                "measured": False,
                "single_run": {
                    "agentcore_runtime_microvm": {"estimate_usd": 0.008, "unit": "$0.0895/vCPU-hr + $0.00945/GB-hr active"},
                    "agentcore_gateway": {"estimate_usd": 0.002, "unit": "$0.005 per 1,000 tool invocations"},
                    "agentcore_policy": {"estimate_usd": 0.002, "unit": "$0.025 per 1,000 Cedar evaluations"},
                    "s3_storage": {"estimate_usd": 0.001, "unit": "1-day runtime artifact lifecycle"},
                    "lambda_and_logs": {"estimate_usd": 0.001},
                    "total_estimate_usd": 0.014,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "Runtime scales to zero; GatewayRateLimit & WorkloadIdentity carry $0 control-plane cost."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0},
            },
            permissions_summary=[
                "GatewayRole scoped strictly to TelecomToolLambda + TelecomPolicyEngine",
                "RuntimeRole scoped strictly to RuntimeArtifactBucket/agent/*, TelecomGateway, and Nova Lite",
            ],
            short_lived_resources=[
                "AWS::BedrockAgentCore::Runtime + AWS::BedrockAgentCore::RuntimeEndpoint + AWS::BedrockAgentCore::WorkloadIdentity",
                "AWS::BedrockAgentCore::Gateway + GatewayTarget + AWS::BedrockAgentCore::GatewayRateLimit (30 RPM / 60k TPM)",
                "AWS::BedrockAgentCore::PolicyEngine + 2 Cedar Policies (ENFORCE: enterprise tier, $1..$250)",
                "AWS::S3::Bucket (TLS-only, 1-day expiry) + AWS::Lambda::Function + AWS::Logs::LogGroup (7-day retention)",
            ],
            could_incur_charges=[
                "AgentCore Runtime active vCPU/memory",
                "AgentCore Gateway & Cedar Policy evaluations",
                "Lambda invocations & CloudWatch Logs",
            ],
        )
    )
