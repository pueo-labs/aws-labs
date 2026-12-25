"""Tests for the zero-credential stdio MCP server and 12-rule Policy-as-Code gate."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.policy_gate import (
    GUARD_POLICY_PATH,
    PRICING_CATALOG_PATH,
    evaluate_template_rules,
    load_pricing_catalog,
    scan_repository,
    to_sarif_210,
)


def _call_mcp_session(messages: list[dict | str]) -> list[dict]:
    """Spawn tools/aws_labs_mcp.py over stdio and verify clean JSON-RPC 2.0 responses."""
    stdin_payload = "\n".join(m if isinstance(m, str) else json.dumps(m) for m in messages) + "\n"
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "aws_labs_mcp.py")],
        input=stdin_payload,
        capture_output=True,
        text=True,
        check=True,
    )
    # Every stdout line must be pure JSON-RPC 2.0 (logs must go strictly to stderr)
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    responses = [json.loads(line) for line in lines]
    assert "Starting aws-labs-research-mcp over stdio" in proc.stderr
    return responses


def test_mcp_server_stdio_handshake_and_tools() -> None:
    responses = _call_mcp_session(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "aws_lab_list", "arguments": {}}},
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "aws_cfn_schema_lookup", "arguments": {"resource_type": "AWS::S3Vectors::Index"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "aws_boto3_operation_lookup",
                    "arguments": {"service": "s3vectors", "operation": "QueryVectors"},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "aws_policy_and_cost_scan", "arguments": {"lab": "s3-vectors-rag"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": "aws_lab_validate_offline", "arguments": {"lab": "s3-vectors-rag", "run_id": "McpTest1"}},
            },
            {"jsonrpc": "2.0", "id": 8, "method": "nonexistent/method"},
            "{bad-json",
        ]
    )

    by_id = {r.get("id"): r for r in responses if r.get("id") is not None}
    assert by_id[1]["result"]["serverInfo"]["name"] == "aws-labs-research-mcp"
    tool_names = {t["name"] for t in by_id[2]["result"]["tools"]}
    assert {
        "aws_cfn_schema_lookup",
        "aws_boto3_operation_lookup",
        "aws_whats_new_data_ai",
        "aws_policy_and_cost_scan",
        "aws_lab_validate_offline",
        "aws_lab_list",
    }.issubset(tool_names)

    lab_list_payload = json.loads(by_id[3]["result"]["content"][0]["text"])
    assert by_id[3]["result"]["isError"] is False
    assert lab_list_payload["data"]["count"] >= 12

    cfn_payload = json.loads(by_id[4]["result"]["content"][0]["text"])
    assert by_id[4]["result"]["isError"] is False
    assert cfn_payload["data"]["typeName"] == "AWS::S3Vectors::Index"

    boto_payload = json.loads(by_id[5]["result"]["content"][0]["text"])
    assert by_id[5]["result"]["isError"] is False
    assert boto_payload["operation"] == "QueryVectors"
    assert "topK" in boto_payload["input_members"]

    gate_payload = json.loads(by_id[6]["result"]["content"][0]["text"])
    assert by_id[6]["result"]["isError"] is False
    assert gate_payload["data"]["passed"] is True

    val_payload = json.loads(by_id[7]["result"]["content"][0]["text"])
    assert by_id[7]["result"]["isError"] is False
    assert val_payload["data"]["summary"]["passed"] is True

    assert by_id[8]["error"]["code"] == -32601
    parse_errs = [r for r in responses if r.get("id") is None and r.get("error", {}).get("code") == -32700]
    assert len(parse_errs) == 1


def test_policy_gate_passes_entire_repository() -> None:
    assert GUARD_POLICY_PATH.exists()
    assert PRICING_CATALOG_PATH.exists()
    report = scan_repository()
    assert report["passed"] is True, json.dumps(report["findings"], indent=2)
    assert report["finding_count"] == 0
    assert report["targets_scanned"] >= 15


@pytest.mark.parametrize(
    ("expected_rule", "template", "price_card"),
    [
        (
            "IAM_NO_ADMIN_WILDCARD",
            {
                "Resources": {
                    "BadRole": {
                        "Type": "AWS::IAM::Role",
                        "Properties": {
                            "AssumeRolePolicyDocument": {"Statement": [{"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"}}]},
                            "Policies": [{"PolicyName": "Admin", "PolicyDocument": {"Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}]}}],
                        },
                    }
                }
            },
            None,
        ),
        (
            "IAM_NO_ROOT_TRUST",
            {
                "Resources": {
                    "RootTrustRole": {
                        "Type": "AWS::IAM::Role",
                        "Properties": {
                            "AssumeRolePolicyDocument": {
                                "Statement": [{"Effect": "Allow", "Principal": {"AWS": "arn:aws:iam::111122223333:root"}}]
                            }
                        },
                    }
                }
            },
            None,
        ),
        (
            "FINOPS_NO_NAT_GATEWAY",
            {"Resources": {"ExpensiveNat": {"Type": "AWS::EC2::NatGateway", "Properties": {}}}},
            None,
        ),
        (
            "FINOPS_NO_PROVISIONED_DDB",
            {
                "Resources": {
                    "ProvisionedTable": {
                        "Type": "AWS::DynamoDB::Table",
                        "Properties": {"BillingMode": "PROVISIONED", "ProvisionedThroughput": {"ReadCapacityUnits": 5, "WriteCapacityUnits": 5}},
                    }
                }
            },
            None,
        ),
        (
            "FINOPS_LOG_RETENTION_BOUNDED",
            {"Resources": {"ForeverLogs": {"Type": "AWS::Logs::LogGroup", "Properties": {"RetentionInDays": 365}}}},
            None,
        ),
        (
            "SEC_S3_PRIVATE_AND_ENCRYPTED",
            {"Resources": {"PublicBucket": {"Type": "AWS::S3::Bucket", "Properties": {}}}},
            None,
        ),
        (
            "SEC_COGNITO_ADMIN_CREATE_AND_LITE",
            {
                "Resources": {
                    "PlusPool": {
                        "Type": "AWS::Cognito::UserPool",
                        "Properties": {"UserPoolTier": "PLUS", "AdminCreateUserConfig": {"AllowAdminCreateUserOnly": False}},
                    }
                }
            },
            None,
        ),
        (
            "SEC_AGENTCORE_MEMORY_DISABLED",
            {"Resources": {"ManagedMem": {"Type": "AWS::BedrockAgentCore::Memory", "Properties": {}}}},
            None,
        ),
        (
            "SEC_DSQL_DELETION_UNPROTECTED_SANDBOX",
            {"Resources": {"ProtectedCluster": {"Type": "AWS::DSQL::Cluster", "Properties": {"DeletionProtectionEnabled": True}}}},
            None,
        ),
        (
            "SEC_CODE_INTERPRETER_SANDBOX_MODE",
            {
                "Resources": {
                    "OpenInterpreter": {
                        "Type": "AWS::BedrockAgentCore::CodeInterpreterCustom",
                        "Properties": {"NetworkConfiguration": {"NetworkMode": "PUBLIC"}},
                    }
                }
            },
            None,
        ),
        (
            "FINOPS_ATHENA_BYTES_CUTOFF",
            {
                "Resources": {
                    "UnboundedAthena": {
                        "Type": "AWS::Athena::WorkGroup",
                        "Properties": {"WorkGroupConfiguration": {"BytesScannedCutoffPerQuery": 5_000_000_000}},
                    }
                }
            },
            None,
        ),
        (
            "COST_MODEL_RESOURCE_COVERAGE",
            {"Resources": {"UnmodeledDsql": {"Type": "AWS::DSQL::Cluster", "Properties": {"DeletionProtectionEnabled": False}}}},
            {"single_run": {"lambda_and_logs": {"estimate_usd": 0.001}}, "excluded_by_default": ["NAT Gateway"]},
        ),
        (
            "SEC_S3_TLS_ONLY_BUCKET_POLICY",
            {
                "Resources": {
                    "NoTlsBucket": {
                        "Type": "AWS::S3::Bucket",
                        "Properties": {
                            "BucketEncryption": {"ServerSideEncryptionConfiguration": []},
                            "PublicAccessBlockConfiguration": {
                                "BlockPublicAcls": True,
                                "BlockPublicPolicy": True,
                                "IgnorePublicAcls": True,
                                "RestrictPublicBuckets": True,
                            },
                            "LifecycleConfiguration": {"Rules": [{"Status": "Enabled", "ExpirationInDays": 1}]},
                        },
                    }
                }
            },
            None,
        ),
        (
            "OPS_LAMBDA_JSON_LOGGING_AND_TRACING",
            {"Resources": {"UnobservedLambda": {"Type": "AWS::Lambda::Function", "Properties": {"Runtime": "python3.12"}}}},
            None,
        ),
        (
            "IAM_NO_ADMIN_WILDCARD",
            {
                "Resources": {
                    "AdminManagedRole": {
                        "Type": "AWS::IAM::Role",
                        "Properties": {
                            "AssumeRolePolicyDocument": {"Statement": [{"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"}}]},
                            "ManagedPolicyArns": ["arn:aws:iam::aws:policy/AdministratorAccess"],
                        },
                    }
                }
            },
            None,
        ),
    ],
)
def test_policy_gate_catches_all_14_mutants(expected_rule: str, template: dict, price_card: dict | None) -> None:
    catalog = load_pricing_catalog()
    findings = evaluate_template_rules(template, source_name="mutant", catalog=catalog, plan_price_card=price_card)
    triggered = {f["rule"] for f in findings}
    assert expected_rule in triggered, f"Expected {expected_rule} in {findings}"


def test_sarif_210_export_and_mcp_traversal_blocked() -> None:
    report = scan_repository()
    sarif = to_sarif_210(report)
    assert sarif["version"] == "2.1.0"
    assert sarif["runs"][0]["results"] == []

    # Verify MCP server blocks path traversal on lab slug and offline_xml
    responses = _call_mcp_session(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "aws_lab_validate_offline", "arguments": {"lab": "../../tools"}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "aws_whats_new_data_ai", "arguments": {"offline_xml": "/etc/passwd"}}},
        ]
    )
    assert responses[0]["result"]["isError"] is True
    assert responses[1]["result"]["isError"] is True
