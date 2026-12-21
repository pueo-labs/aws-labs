#!/usr/bin/env python3
"""Plan stage: dry-run summary with no AWS apply."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    LAB_ROOT,
    TEMPLATE_PATH,
    ensure_run_id,
    load_manifest,
    price_card,
    stack_name,
    template_digest,
)


def build_plan(run_id: str, region: str, model_id: str) -> dict:
    manifest = load_manifest()
    digest = template_digest()
    return {
        "stage": "Plan",
        "account_class": "sandbox-only (operator must confirm allowlisted sandbox account)",
        "region": region,
        "model_id": model_id,
        "run_id": run_id,
        "stack_name": stack_name(run_id),
        "template": str(TEMPLATE_PATH.relative_to(LAB_ROOT.parent.parent)),
        "template_digest_sha256": digest,
        "manifest_version": manifest.get("version"),
        "live_status_label": manifest.get("live_status_label", "ready-for-sandbox-test"),
        "permissions_summary": [
            "CallerRole: InvokeHarness, InvokeGateway (direct tool tests), read lab state",
            "HarnessExecutionRole: pinned Bedrock InvokeModel/Converse, InvokeGateway; Deny CreateMemory",
            "GatewayRole: lambda:InvokeFunction on MemberOps Lambda + PolicyEngine evaluation",
            "LambdaExecutionRole: basic logs + PutItem/Query/Scan/DeleteItem on MemberOpsLedgerTable",
            "WebAppExecutionRole: Bedrock Converse, InvokeHarness, InvokeGateway, FilterLogEvents, Scan/DeleteItem on LedgerTable, Cognito InitiateAuth",
        ],
        "short_lived_resources": [
            "AWS::BedrockAgentCore::Harness",
            "AWS::BedrockAgentCore::Gateway",
            "AWS::BedrockAgentCore::GatewayTarget",
            "AWS::BedrockAgentCore::PolicyEngine",
            "AWS::BedrockAgentCore::Policy (permit safe + permit <=5000 + forbid >5000)",
            "AWS::BedrockAgentCore::ResourcePolicy (gateway)",
            "AWS::DynamoDB::Table (PAY_PER_REQUEST synthetic ledger)",
            "AWS::ApiGatewayV2::Api + Authorizer(JWT) + Stage (throttled)",
            "AWS::Cognito::UserPool + UserPoolClient",
            "AWS::Lambda::Function x2 (synthetic tools + web BFF)",
            "AWS::Logs::LogGroup x2 (1-day retention)",
            "AWS::IAM::Role x5 (caller, harness, gateway, lambda, webapp)",
        ],
        "optional_excluded": manifest.get("frugal_defaults"),
        "could_incur_charges": [
            "AgentCore Runtime microVM session time (via Harness)",
            "AgentCore Gateway invocations",
            "AgentCore Policy authorization requests",
            "Bedrock model inference (separately billed)",
            "Lambda invocations and CloudWatch Logs",
        ],
        "price_card": price_card(manifest),
        "next_step": (
            "Review this plan, then run scripts/deploy.sh --sandbox-confirm yes-sandbox "
            f"--run-id {run_id} --region {region}"
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="AgentCore Member Operations lab plan (dry-run)")
    parser.add_argument("--run-id", required=True, help="Unique RunId for this sandbox attempt")
    parser.add_argument("--region", default="us-west-2")
    parser.add_argument("--model-id", default="amazon.nova-lite-v1:0")
    args = parser.parse_args()
    run_id = ensure_run_id(args.run_id)
    plan = build_plan(run_id, args.region, args.model_id)
    import json

    print(json.dumps(plan, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
