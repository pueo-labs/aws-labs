#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
for p in (str(LAB_ROOT), str(LAB_ROOT.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.evaluator_rubric import run_fixture_suite, run_sandboxed_code_and_evaluate_live

from shared.aws_labs_core.lab_cli import run_validate_cli


def _live_checks(_run_id: str, inv: dict, region: str) -> list[dict]:
    ac = boto3.client("bedrock-agentcore", region_name=region)
    ci_id = inv["outputs"]["CodeInterpreterArn"].split("/")[-1]
    ev_id = inv["outputs"]["EvaluatorArn"].split("/")[-1]
    return run_sandboxed_code_and_evaluate_live(
        code_interpreter_id=ci_id,
        evaluator_id=ev_id,
        agentcore_client=ac,
    )


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=lambda _rid: run_fixture_suite(),
            live_runner=_live_checks,
            negative_control_desc="Margin-floor violation and hallucinated reorder point both receive 0.0 Evaluator score",
        )
    )
