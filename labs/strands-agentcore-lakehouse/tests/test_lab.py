"""Offline tests for labs/strands-agentcore-lakehouse ($0.00 AWS spend)."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import boto3
from botocore.stub import ANY, Stubber

LAB_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = LAB_ROOT.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(LAB_ROOT / "src"))

from supply_agent import (  # type: ignore[import-not-found]
    invoke_strands_runtime,
    lambda_handler,
    stream_rows_to_s3_tables,
)

from shared.aws_labs_core.lifecycle import run_cfn_lint


def test_cfn_lint_strands_agentcore_runtime_template() -> None:
    ok, findings = run_cfn_lint(
        LAB_ROOT / "infra" / "template.yaml",
        parameters=["RunId=TestStrands1", "SandboxConfirm=yes-sandbox", "LogRetentionDays=7"],
    )
    assert ok is True, findings


def test_offline_cedar_positive_and_negative_controls() -> None:
    allow = lambda_handler(
        {"mode": "offline", "sku": "SERVO-AX9", "warehouse_zone": "approved_zone", "quantity": 120},
        None,
    )
    assert allow["authorization"]["decision"] == "ALLOW"
    assert allow["s3_tables_putrows"]["accepted_rows"] == 1

    deny_zone = lambda_handler(
        {"mode": "offline", "sku": "SERVO-AX9", "warehouse_zone": "embargoed_zone", "quantity": 50},
        None,
    )
    assert deny_zone["authorization"]["decision"] == "DENY"
    assert deny_zone["authorization"]["error_code"] == -32002
    assert deny_zone["s3_tables_putrows"]["executed"] is False

    deny_qty = lambda_handler(
        {"mode": "offline", "sku": "SENSOR-44", "warehouse_zone": "approved_zone", "quantity": 1500},
        None,
    )
    assert deny_qty["authorization"]["decision"] == "DENY"
    assert deny_qty["s3_tables_putrows"]["executed"] is False


def test_botocore_stubber_s3tables_putrows_and_invoke_agent_runtime() -> None:
    st_client = boto3.client("s3tables", region_name="us-west-2")
    ac_client = boto3.client("bedrock-agentcore", region_name="us-west-2")

    table_arn = "arn:aws:s3tables:us-west-2:111122223333:bucket/atlas-supply-111122223333-Test1/table/11111111-2222-3333-4444-555555555555"
    runtime_arn = "arn:aws:bedrock-agentcore:us-west-2:111122223333:runtime/AtlasSupplyStrandsTest1-abc123"

    with Stubber(st_client) as st_stub, Stubber(ac_client) as ac_stub:
        st_stub.add_response(
            "put_rows",
            {"acceptedRows": 1},
            {
                "tableARN": table_arn,
                "payload": ANY,
                "payloadFormat": "JSON",
            },
        )
        put_res = stream_rows_to_s3_tables(
            table_arn=table_arn,
            rows=[{"event_id": "REORD-1", "sku": "SERVO-AX9", "warehouse_zone": "approved_zone", "quantity": 120}],
            s3tables_client=st_client,
        )
        assert put_res["accepted_rows"] == 1

        ac_stub.add_response(
            "invoke_agent_runtime",
            {
                "runtimeSessionId": "atlas-strands-sess-11111111-2222-3333-4444-555555555555",
                "contentType": "application/json",
                "statusCode": 200,
                "response": io.BytesIO(json.dumps({"status": "reordered", "accepted_rows": 1}).encode("utf-8")),
            },
            {
                "agentRuntimeArn": runtime_arn,
                "runtimeSessionId": ANY,
                "contentType": "application/json",
                "accept": "application/json",
                "payload": ANY,
            },
        )
        rt_res = invoke_strands_runtime(
            agent_runtime_arn=runtime_arn,
            prompt_payload={"prompt": "Reorder 120 SERVO-AX9 for US-WEST-A"},
            agentcore_client=ac_client,
        )
        assert rt_res["status_code"] == 200
        assert rt_res["response_body"]["accepted_rows"] == 1
