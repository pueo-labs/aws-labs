"""Offline cfn-lint, controls, and botocore Stubber tests for entity-resolution-patient-dedup."""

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
    spec = importlib.util.spec_from_file_location("er_patient_dedup", LAB_ROOT / "src" / "patient_dedup.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["er_patient_dedup"] = mod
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
            "RunId=ErMpi01",
            "BucketSuffix=ermpi01",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_offline_controls_and_botocore_stubber_wire_contract() -> None:
    mod = _load_src()
    out = mod.lambda_handler({"mode": "offline"}, None)
    assert out["golden_patient_clusters"] == 2
    assert out["duplicates_merged"] == 1

    er = boto3.client("entityresolution", region_name="us-west-2")
    s3t = boto3.client("s3tables", region_name="us-west-2")
    tbl_arn = "arn:aws:s3tables:us-west-2:123456789012:bucket/awslabs-ermpi-tbl-ermpi01/table/tbl-mpi-01"
    now = datetime(2026, 12, 25, tzinfo=timezone.utc)

    with Stubber(er) as s_er, Stubber(s3t) as s_s3t:
        s_er.add_response(
            "start_matching_job",
            {"jobId": "job-mpi-001"},
            {"workflowName": "CascadeMpiDedup_ErMpi01"},
        )
        s_er.add_response(
            "get_matching_job",
            {"jobId": "job-mpi-001", "status": "SUCCEEDED", "startTime": now},
            {"workflowName": "CascadeMpiDedup_ErMpi01", "jobId": "job-mpi-001"},
        )
        s_er.add_response(
            "get_match_id",
            {"matchId": "MPI-A1B2C3D4E5F6", "matchRule": "ExactHashedEmailAndDob"},
            {"workflowName": "CascadeMpiDedup_ErMpi01", "record": ANY, "applyNormalization": True},
        )
        s_s3t.add_response(
            "put_rows",
            {"acceptedRows": 1},
            {"tableARN": tbl_arn, "payloadFormat": "JSON", "payload": ANY},
        )
        checks = mod.run_live_validation(
            workflow_name="CascadeMpiDedup_ErMpi01",
            golden_table_arn=tbl_arn,
            er_client=er,
            s3tables_client=s3t,
        )
        assert all(c["pass"] for c in checks)
