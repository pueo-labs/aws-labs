#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
for p in (str(LAB_ROOT), str(LAB_ROOT.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.flow_dag import run_fixture_suite, run_live_validation

from shared.aws_labs_core.lab_cli import run_validate_cli


def _live_checks(_run_id: str, inv: dict, region: str) -> list[dict]:
    agent_rt = boto3.client("bedrock-agent-runtime", region_name=region)
    brk_rt = boto3.client("bedrock-runtime", region_name=region)
    return run_live_validation(
        flow_arn=inv["outputs"]["FlowArn"],
        alias_arn=inv["outputs"]["FlowAliasArn"],
        guardrail_arn=inv["outputs"]["GuardrailArn"],
        guardrail_version=inv["outputs"].get("GuardrailVersion", "1"),
        agent_runtime_client=agent_rt,
        bedrock_runtime_client=brk_rt,
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=lambda _rid: run_fixture_suite(),
            live_runner=_live_checks,
            negative_control_desc="Autonomous substation breaker-trip command blocked by Bedrock Guardrail",
        )
    )
