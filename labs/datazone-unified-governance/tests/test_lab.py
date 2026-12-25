"""Offline cfn-lint, controls, and botocore Stubber tests for datazone-unified-governance."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import boto3
from botocore.stub import Stubber

LAB_ROOT = Path(__file__).resolve().parent.parent


def _load_src():
    spec = importlib.util.spec_from_file_location("dz_mesh_governor", LAB_ROOT / "src" / "mesh_governor.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["dz_mesh_governor"] = mod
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
            "RunId=DzGov01",
            "BucketSuffix=dzgov01",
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
    assert out["granted_count"] == 1
    assert out["denied_count"] == 2

    dz = boto3.client("datazone", region_name="us-west-2")
    with Stubber(dz) as stub:
        stub.add_response(
            "get_domain",
            {
                "id": "dzd_1234567890",
                "status": "AVAILABLE",
                "domainVersion": "V2",
                "name": "AegisMeshDomain-DzGov01",
                "domainExecutionRole": "arn:aws:iam::123456789012:role/DataZoneDomainRole",
            },
            {"identifier": "dzd_1234567890"},
        )
        stub.add_response(
            "get_project",
            {
                "id": "proj1234567890",
                "domainId": "dzd_1234567890",
                "name": "CreditCopilotConsumer-DzGov01",
                "createdBy": "admin",
                "projectStatus": "ACTIVE",
            },
            {"domainIdentifier": "dzd_1234567890", "identifier": "proj1234567890"},
        )
        checks = mod.run_live_validation(
            domain_id="dzd_1234567890",
            project_id="proj1234567890",
            datazone_client=dz,
        )
        assert all(c["pass"] for c in checks)
