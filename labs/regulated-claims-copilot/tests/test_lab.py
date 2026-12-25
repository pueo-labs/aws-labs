"""Offline tests for the composed 5-plane regulated claims pilot blueprint ($0 AWS spend)."""

from __future__ import annotations

import sys
from pathlib import Path

import boto3
from botocore.stub import ANY, Stubber

LAB_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = LAB_ROOT.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(LAB_ROOT / "src"))

from claims_copilot import (  # type: ignore[import-not-found]
    adjudicate_claim_offline,
    lambda_handler,
    load_pilot_cases,
    run_aws_five_plane_wire,
)

from shared.aws_labs_core.lifecycle import run_cfn_lint


def test_cfn_lint_composed_5_plane_blueprint() -> None:
    ok, findings = run_cfn_lint(
        LAB_ROOT / "infra" / "template.yaml",
        parameters=["RunId=PilotTest1", "BucketSuffix=pilottest1", "SandboxConfirm=yes-sandbox", "RegionPin=us-west-2", "LogRetentionDays=7"],
    )
    assert ok is True, findings


def test_offline_all_four_controls_and_handler() -> None:
    cases = load_pilot_cases()
    assert len(cases) == 4
    for c in cases:
        res = adjudicate_claim_offline(c)
        assert res["outcome"] == c["expected_outcome"]
        assert res["plane_5_s3tables_audit_rows"] == 1

    h = lambda_handler({"mode": "offline"}, None)
    assert h["adjudication"]["outcome"] == "SETTLED_AND_AUDITED"


def test_botocore_stubber_five_plane_wire_contract() -> None:
    s3v = boto3.client("s3vectors", region_name="us-west-2")
    br = boto3.client("bedrock-runtime", region_name="us-west-2")
    dsql = boto3.client("dsql", region_name="us-west-2")
    s3t = boto3.client("s3tables", region_name="us-west-2")

    idx_arn = "arn:aws:s3vectors:us-west-2:111122223333:bucket/vanguard-polvec-111122223333-pilot01/index/policy-clauses-pilot01"
    tbl_arn = "arn:aws:s3tables:us-west-2:111122223333:bucket/vanguard-audit-111122223333-pilot01/table/11111111-2222-3333-4444-555555555555"

    with Stubber(s3v) as s3v_s, Stubber(br) as br_s, Stubber(dsql) as dq_s, Stubber(s3t) as s3t_s:
        s3v_s.add_response(
            "query_vectors",
            {"vectors": [{"key": "POL-2026-WIND-STD", "metadata": {"status": "active"}}], "distanceMetric": "cosine"},
            {"indexArn": idx_arn, "topK": 2, "queryVector": {"float32": [0.01, 0.01, 0.01, 0.01]}, "filter": {"status": "active"}, "returnMetadata": True},
        )
        br_s.add_response(
            "apply_guardrail",
            {
                "usage": {
                    "topicPolicyUnits": 0,
                    "contentPolicyUnits": 0,
                    "wordPolicyUnits": 0,
                    "sensitiveInformationPolicyUnits": 0,
                    "sensitiveInformationPolicyFreeUnits": 0,
                    "contextualGroundingPolicyUnits": 0,
                },
                "action": "NONE",
                "outputs": [],
                "assessments": [],
            },
            {
                "guardrailIdentifier": "gr-pilot-1234",
                "guardrailVersion": "1",
                "source": "OUTPUT",
                "content": ANY,
            },
        )
        dq_s.add_response(
            "get_cluster",
            {
                "identifier": "abc123clusterid",
                "arn": "arn:aws:dsql:us-west-2:111122223333:cluster/abc123clusterid",
                "status": "ACTIVE",
                "creationTime": "2026-12-24T00:00:00Z",
                "deletionProtectionEnabled": False,
            },
            {"identifier": "abc123clusterid"},
        )
        s3t_s.add_response(
            "put_rows",
            {"acceptedRows": 1},
            {"tableARN": tbl_arn, "payload": ANY, "payloadFormat": "JSON"},
        )
        out = run_aws_five_plane_wire(
            vector_index_arn=idx_arn,
            guardrail_id="gr-pilot-1234",
            guardrail_version="1",
            dsql_cluster_id="abc123clusterid",
            audit_table_arn=tbl_arn,
            claim_id="CLM-2026-001",
            payout_usd=1850,
            s3vectors_client=s3v,
            bedrock_runtime_client=br,
            dsql_client=dsql,
            s3tables_client=s3t,
        )
        assert out["vectors_returned"] == 1
        assert out["guardrail_action"] == "NONE"
        assert out["dsql_status"] == "ACTIVE"
        assert out["audit_rows_accepted"] == 1
