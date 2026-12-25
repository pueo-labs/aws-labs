"""Offline tests for labs/s3-metadata-governance ($0.00 AWS spend)."""

from __future__ import annotations

import sys
from pathlib import Path

import boto3
from botocore.stub import Stubber

LAB_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = LAB_ROOT.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(LAB_ROOT / "src"))

from metadata_auditor import lambda_handler, run_aws_metadata_audit  # type: ignore[import-not-found]

from shared.aws_labs_core.lifecycle import run_cfn_lint


def test_cfn_lint_s3_metadata_v2_template() -> None:
    ok, findings = run_cfn_lint(
        LAB_ROOT / "infra" / "template.yaml",
        parameters=["RunId=TestMeta1", "SandboxConfirm=yes-sandbox", "BucketSuffix=testmeta1", "LogRetentionDays=7"],
    )
    assert ok is True, findings


def test_offline_pii_audit_and_cutoff() -> None:
    pos = lambda_handler({"mode": "offline", "partition_pruned": True}, None)["audit"]
    assert pos["status"] == "SUCCEEDED"
    assert pos["violation_count"] == 2
    assert pos["compliant_count"] == 2
    flagged = {v["key"]: set(v["reasons"]) for v in pos["violations"]}
    assert "MISSING_SSE_KMS_FOR_RESTRICTED_PII" in flagged["ledger/2026/12/24/customer-kyc-002-misconfigured.parquet"]
    assert "MISSING_RETENTION_CLASS_TAG" in flagged["ledger/2026/12/24/wire-audit-untagged.csv"]

    neg = lambda_handler({"mode": "offline", "partition_pruned": False}, None)["audit"]
    assert neg["status"] == "CANCELLED_BY_WORKGROUP_CUTOFF"
    assert neg["bytes_scanned"] > neg["bytes_cutoff"]


def test_botocore_stubber_s3_metadata_v2_and_athena_wire_contract() -> None:
    s3 = boto3.client("s3", region_name="us-west-2")
    athena = boto3.client("athena", region_name="us-west-2")

    with Stubber(s3) as s3_stub, Stubber(athena) as ath_stub:
        s3_stub.add_response(
            "get_bucket_metadata_configuration",
            {
                "GetBucketMetadataConfigurationResult": {
                    "MetadataConfigurationResult": {
                        "DestinationResult": {"TableBucketType": "aws"},
                        "JournalTableConfigurationResult": {
                            "TableStatus": "ACTIVE",
                            "TableName": "journal",
                            "RecordExpiration": {"Expiration": "ENABLED", "Days": 7},
                        },
                        "InventoryTableConfigurationResult": {
                            "ConfigurationState": "ENABLED",
                            "TableStatus": "ACTIVE",
                            "TableName": "inventory",
                        },
                    }
                }
            },
            {"Bucket": "sentinel-vault-demo01-111122223333"},
        )
        ath_stub.add_response(
            "start_query_execution",
            {"QueryExecutionId": "11111111-2222-3333-4444-555555555555"},
            {
                "QueryString": "SELECT key FROM aws_s3_metadata.journal LIMIT 10",
                "WorkGroup": "sentinel-meta-wg-Test01",
                "QueryExecutionContext": {"Database": "default"},
            },
        )
        out = run_aws_metadata_audit(
            bucket_name="sentinel-vault-demo01-111122223333",
            workgroup="sentinel-meta-wg-Test01",
            query_string="SELECT key FROM aws_s3_metadata.journal LIMIT 10",
            s3_client=s3,
            athena_client=athena,
        )
        assert out["query_execution_id"] == "11111111-2222-3333-4444-555555555555"
        assert out["metadata_configuration"]["JournalTableConfigurationResult"]["TableStatus"] == "ACTIVE"
