"""Offline cfn-lint, controls, and botocore Stubber tests for agentcore-browser-online-eval."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import boto3
from botocore.stub import ANY, Stubber

LAB_ROOT = Path(__file__).resolve().parent.parent


def _load_src():
    spec = importlib.util.spec_from_file_location("ac_browser_auditor", LAB_ROOT / "src" / "browser_auditor.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ac_browser_auditor"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_cfn_lint_strict() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from cfnlint.runner import main; sys.exit(main())",
            str(LAB_ROOT / "infra" / "template.yaml"),
            "--regions",
            "us-west-2",
            "--parameters",
            "RunId=BrEval01",
            "BucketSuffix=breval01",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_offline_controls_and_botocore_stubber_wire_contract() -> None:
    mod = _load_src()
    out = mod.lambda_handler({"mode": "offline"}, None)
    assert out["passed_count"] == 1
    assert out["failed_count"] == 2

    client = boto3.client("bedrock-agentcore", region_name="us-west-2")
    now = datetime(2026, 12, 25, tzinfo=timezone.utc)
    with Stubber(client) as stub:
        stub.add_response(
            "start_browser_session",
            {"browserIdentifier": "br-001", "sessionId": "sess-001", "createdAt": now},
            {"browserIdentifier": "br-001", "name": "halcyon-fare-audit", "sessionTimeoutSeconds": 120},
        )
        stub.add_response(
            "get_browser_session",
            {"browserIdentifier": "br-001", "sessionId": "sess-001", "createdAt": now, "status": "READY"},
            {"browserIdentifier": "br-001", "sessionId": "sess-001"},
        )
        stub.add_response(
            "stop_browser_session",
            {"browserIdentifier": "br-001", "sessionId": "sess-001", "lastUpdatedAt": now},
            {"browserIdentifier": "br-001", "sessionId": "sess-001"},
        )
        stub.add_response(
            "evaluate",
            {"evaluationResults": [{"evaluatorArn": "arn:aws:bedrock-agentcore:us-west-2:123456789012:evaluator/ev-1", "evaluatorId": "ev-1", "evaluatorName": "FareComplianceEval", "value": 1.0, "context": {"spanContext": {"sessionId": "sess-001"}}}]},
            {"evaluatorId": "ev-1", "evaluationInput": ANY},
        )
        stub.add_response(
            "evaluate",
            {"evaluationResults": [{"evaluatorArn": "arn:aws:bedrock-agentcore:us-west-2:123456789012:evaluator/ev-1", "evaluatorId": "ev-1", "evaluatorName": "FareComplianceEval", "value": 0.0, "context": {"spanContext": {"sessionId": "sess-001"}}}]},
            {"evaluatorId": "ev-1", "evaluationInput": ANY},
        )
        checks = mod.run_live_validation(browser_id="br-001", evaluator_id="ev-1", agentcore_client=client)
        assert all(c["pass"] for c in checks)
