"""Offline cfn-lint, controls, and botocore Stubber tests for agentcore-gateway-traffic-governance."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import boto3
from botocore.stub import Stubber

LAB_ROOT = Path(__file__).resolve().parent.parent


def _load_src():
    spec = importlib.util.spec_from_file_location("ac_traffic_governor", LAB_ROOT / "src" / "traffic_governor.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ac_traffic_governor"] = mod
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
            "RunId=GwGov01",
            "BucketSuffix=gwgov01",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_offline_controls_and_botocore_stubber_wire_contract() -> None:
    mod = _load_src()
    out = mod.lambda_handler({"mode": "offline"}, None)
    assert out["allowed_count"] == 1
    assert out["throttled_count"] == 1
    assert out["cedar_denied_count"] == 2

    ctrl = boto3.client("bedrock-agentcore-control", region_name="us-west-2")
    data = boto3.client("bedrock-agentcore", region_name="us-west-2")
    now = datetime(2026, 12, 25, tzinfo=timezone.utc)
    with Stubber(ctrl) as s_ctrl, Stubber(data) as s_data:
        s_ctrl.add_response(
            "get_gateway_rate_limit",
            {
                "gatewayIdentifier": "solari-gw-0123456789",
                "rateLimitId": "rl-001",
                "status": "ACTIVE",
                "dimensionKeys": ["toolName", "$.context.iam.principal"],
                "entries": [{"dimensions": {"toolName": "apply_service_credit", "$.context.iam.principal": "*"}}],
                "createdAt": now,
                "updatedAt": now,
            },
            {"gatewayIdentifier": "solari-gw-0123456789", "rateLimitId": "rl-001"},
        )
        s_data.add_response(
            "get_workload_access_token",
            {"workloadAccessToken": "syn-jwt-token-001"},
            {"workloadName": "solari-tenant-id-GwGov01"},
        )
        checks = mod.run_live_validation(
            workload_name="solari-tenant-id-GwGov01",
            gateway_id="solari-gw-0123456789",
            rate_limit_id="rl-001",
            agentcore_control_client=ctrl,
            agentcore_data_client=data,
        )
        assert all(c["pass"] for c in checks)
