"""Offline cfn-lint, controls, and botocore Stubber tests for agentcore-gateway-rules-oauth."""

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
    spec = importlib.util.spec_from_file_location("ac_gw_router", LAB_ROOT / "src" / "gateway_router.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ac_gw_router"] = mod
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
            "RunId=GwRule01",
            "SandboxConfirm=yes-sandbox",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_offline_controls_and_botocore_stubber_wire_contract() -> None:
    mod = _load_src()
    out = mod.lambda_handler({"mode": "offline"}, None)
    assert out["routed_count"] == 2
    assert out["blocked_count"] == 2

    ctrl = boto3.client("bedrock-agentcore-control", region_name="us-west-2")
    now = datetime(2026, 12, 25, tzinfo=timezone.utc)
    with Stubber(ctrl) as stub:
        rid = "11111111-1111-1111-1111-111111111111"
        stub.add_response(
            "get_gateway_rule",
            {
                "gatewayArn": "arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/veridian-gw-0123456789",
                "ruleId": rid,
                "status": "ACTIVE",
                "priority": 10,
                "actions": [{"routeToTarget": {"staticRoute": {"targetName": "PrimaryPortfolioTarget"}}}],
                "createdAt": now,
                "updatedAt": now,
            },
            {"gatewayIdentifier": "veridian-gw-0123456789", "ruleId": rid},
        )
        stub.add_response(
            "get_configuration_bundle",
            {
                "bundleId": "VeridianAdvisoryCfgGwRule01-0123456789",
                "bundleArn": "arn:aws:bedrock-agentcore:us-west-2:123456789012:configuration-bundle/VeridianAdvisoryCfgGwRule01-0123456789",
                "bundleName": "VeridianAdvisoryCfgGwRule01",
                "versionId": rid,
                "components": {},
                "createdAt": now,
                "updatedAt": now,
            },
            {"bundleId": "VeridianAdvisoryCfgGwRule01-0123456789"},
        )
        stub.add_response(
            "get_oauth2_credential_provider",
            {
                "clientSecretArn": {"secretArn": "arn:aws:secretsmanager:us-west-2:123456789012:secret:synthetic-oauth-001"},
                "credentialProviderArn": "arn:aws:bedrock-agentcore:us-west-2:123456789012:token-vault/default/oauth2credentialprovider/veridian-custodian-oauth-GwRule01",
                "name": "veridian-custodian-oauth-GwRule01",
                "credentialProviderVendor": "CustomOauth2",
                "oauth2ProviderConfigOutput": {
                    "customOauth2ProviderConfig": {
                        "oauthDiscovery": {
                            "authorizationServerMetadata": {
                                "issuer": "https://auth.veridian-synthetic.example",
                                "authorizationEndpoint": "https://auth.veridian-synthetic.example/oauth2/authorize",
                                "tokenEndpoint": "https://auth.veridian-synthetic.example/oauth2/token",
                            }
                        }
                    }
                },
                "createdTime": now,
                "lastUpdatedTime": now,
            },
            {"name": "veridian-custodian-oauth-GwRule01"},
        )
        checks = mod.run_live_validation(
            gateway_id="veridian-gw-0123456789",
            rule_id=rid,
            bundle_id="VeridianAdvisoryCfgGwRule01-0123456789",
            oauth_name="veridian-custodian-oauth-GwRule01",
            agentcore_control_client=ctrl,
        )
        assert all(c["pass"] for c in checks)
