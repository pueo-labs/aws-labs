"""Offline cfn-lint, controls, and botocore Stubber tests for clean-rooms-ml-id-mapping."""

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
    spec = importlib.util.spec_from_file_location("crml_lookalike", LAB_ROOT / "src" / "lookalike_engine.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["crml_lookalike"] = mod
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
            "RunId=CrMl01",
            "BucketSuffix=crml01",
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
    assert out["generated_count"] == 1
    assert out["blocked_or_suppressed_count"] == 2

    crml = boto3.client("cleanroomsml", region_name="us-west-2")
    cr = boto3.client("cleanrooms", region_name="us-west-2")
    now = datetime(2026, 12, 25, tzinfo=timezone.utc)
    ds_arn = "arn:aws:cleanrooms-ml:us-west-2:123456789012:training-dataset/11111111-1111-1111-1111-111111111111"
    mem_id = "22222222-2222-2222-2222-222222222222"
    tpl_id = "33333333-3333-3333-3333-333333333333"

    with Stubber(crml) as s_ml, Stubber(cr) as s_cr:
        s_ml.add_response(
            "get_training_dataset",
            {
                "createTime": now,
                "updateTime": now,
                "trainingDatasetArn": ds_arn,
                "name": "HarborLookalikeDataset_CrMl01",
                "trainingData": [
                    {
                        "type": "INTERACTIONS",
                        "inputConfig": {
                            "schema": [{"columnName": "user_id_sha256", "columnTypes": ["USER_ID"]}],
                            "dataSource": {"glueDataSource": {"tableName": "publisher_interactions", "databaseName": "awslabs_crml_crml01"}},
                        },
                    }
                ],
                "status": "ACTIVE",
                "roleArn": "arn:aws:iam::123456789012:role/CleanRoomsMlRole",
            },
            {"trainingDatasetArn": ds_arn},
        )
        s_cr.add_response(
            "get_analysis_template",
            {
                "analysisTemplate": {
                    "id": tpl_id,
                    "arn": f"arn:aws:cleanrooms:us-west-2:123456789012:membership/{mem_id}/analysistemplate/{tpl_id}",
                    "collaborationId": mem_id,
                    "collaborationArn": f"arn:aws:cleanrooms:us-west-2:123456789012:collaboration/{mem_id}",
                    "membershipId": mem_id,
                    "membershipArn": f"arn:aws:cleanrooms:us-west-2:123456789012:membership/{mem_id}",
                    "name": "approved_overlap_agg_CrMl01",
                    "createTime": now,
                    "updateTime": now,
                    "schema": {"referencedTables": ["publisher_interactions"]},
                    "format": "SQL",
                    "source": {"text": "SELECT COUNT(*) FROM publisher_interactions"},
                    "analysisParameters": [],
                }
            },
            {"membershipIdentifier": mem_id, "analysisTemplateIdentifier": tpl_id},
        )
        checks = mod.run_live_validation(
            training_dataset_arn=ds_arn,
            membership_id=mem_id,
            analysis_template_id=tpl_id,
            cleanroomsml_client=crml,
            cleanrooms_client=cr,
        )
        assert all(c["pass"] for c in checks)
