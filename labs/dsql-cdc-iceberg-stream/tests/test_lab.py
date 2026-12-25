"""Offline cfn-lint, controls, and botocore Stubber tests for dsql-cdc-iceberg-stream."""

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
    spec = importlib.util.spec_from_file_location("dsql_cdc_surveillance", LAB_ROOT / "src" / "cdc_surveillance.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["dsql_cdc_surveillance"] = mod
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
            "RunId=DsqlCdc01",
            "BucketSuffix=dsqlcdc01",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_offline_controls_and_botocore_stubber_wire_contract() -> None:
    mod = _load_src()
    out = mod.lambda_handler({"mode": "offline"}, None)
    assert out["iceberg_putrows_accepted"] == 2
    assert out["wash_trades_flagged"] == 1
    assert out["quarantined_count"] == 1

    dsql = boto3.client("dsql", region_name="us-west-2")
    s3t = boto3.client("s3tables", region_name="us-west-2")
    tb_arn = "arn:aws:s3tables:us-west-2:123456789012:bucket/awslabs-trade-cdc-dsqlcdc01"
    tbl_arn = f"{tb_arn}/table/tbl-001"
    now = datetime(2026, 12, 25, tzinfo=timezone.utc)

    with Stubber(dsql) as s_dsql, Stubber(s3t) as s_s3t:
        s_dsql.add_response(
            "get_stream",
            {
                "clusterIdentifier": "abcdefghijklmnopqrstuvwxyz",
                "streamIdentifier": "zyxwvutsrqponmlkjihgfedcba",
                "arn": "arn:aws:dsql:us-west-2:123456789012:cluster/abcdefghijklmnopqrstuvwxyz/stream/zyxwvutsrqponmlkjihgfedcba",
                "status": "ACTIVE",
                "creationTime": now,
                "format": "JSON",
                "ordering": "UNORDERED",
                "targetDefinition": {
                    "kinesis": {
                        "streamArn": "arn:aws:kinesis:us-west-2:123456789012:stream/awslabs-dsql-cdc-DsqlCdc01",
                        "roleArn": "arn:aws:iam::123456789012:role/DsqlStreamWriterRole",
                    }
                },
            },
            {"clusterIdentifier": "abcdefghijklmnopqrstuvwxyz", "streamIdentifier": "zyxwvutsrqponmlkjihgfedcba"},
        )
        s_s3t.add_response(
            "get_table",
            {
                "name": "cdc_trade_events",
                "type": "customer",
                "tableARN": tbl_arn,
                "namespace": ["trade_surveillance"],
                "versionToken": "v1",
                "metadataLocation": "s3://bucket/meta.json",
                "warehouseLocation": "s3://bucket/warehouse",
                "createdAt": now,
                "createdBy": "123456789012",
                "modifiedAt": now,
                "modifiedBy": "123456789012",
                "ownerAccountId": "123456789012",
                "format": "ICEBERG",
            },
            {"tableBucketARN": tb_arn, "namespace": "trade_surveillance", "name": "cdc_trade_events"},
        )
        s_s3t.add_response(
            "put_rows",
            {"acceptedRows": 1},
            {
                "tableARN": tbl_arn,
                "payloadFormat": "JSON",
                "payload": ANY,
            },
        )
        checks = mod.run_live_validation(
            cluster_id="abcdefghijklmnopqrstuvwxyz",
            stream_id="zyxwvutsrqponmlkjihgfedcba",
            table_bucket_arn=tb_arn,
            dsql_client=dsql,
            s3tables_client=s3t,
        )
        assert all(c["pass"] for c in checks)
