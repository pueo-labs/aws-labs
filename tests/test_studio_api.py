"""Integration tests for tools/lab_ctl.py Live Local Python Architecture Studio APIs ($0 AWS spend)."""

from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.lab_ctl import create_studio_server


@pytest.fixture(scope="module")
def studio_base_url():
    server = create_studio_server("127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _req(url: str, *, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def test_studio_health_and_labs(studio_base_url: str) -> None:
    status, health = _req(f"{studio_base_url}/api/health")
    assert status == 200
    assert health["status"] == "ok"
    assert health["mode"] == "live_local_python"
    assert health["aws_spend_usd"] == 0.0
    assert health["lab_count"] >= 12

    status, labs = _req(f"{studio_base_url}/api/labs")
    assert status == 200
    assert labs["count"] == health["lab_count"]
    slugs = {item["slug"] for item in labs["labs"]}
    assert "s3-vectors-rag" in slugs
    assert "agentcore-member-services" in slugs


def test_studio_artifacts_plan_validate_audit_invoke(studio_base_url: str) -> None:
    status, artifacts = _req(f"{studio_base_url}/api/lab/s3-vectors-rag/artifacts")
    assert status == 200
    assert artifacts["slug"] == "s3-vectors-rag"
    assert "AWS::S3Vectors::Index" in artifacts["template_yaml"]
    assert len(artifacts["sources"]) >= 1

    status, plan = _req(f"{studio_base_url}/api/lab/s3-vectors-rag/plan")
    assert status == 200
    assert plan["lab"] == "s3-vectors-rag"
    assert "price_card" in plan

    status, val = _req(
        f"{studio_base_url}/api/lab/s3-vectors-rag/validate",
        method="POST",
        body={"run_id": "StudioApi01"},
    )
    assert status == 200
    assert val["summary"]["passed"] is True

    status, audit = _req(
        f"{studio_base_url}/api/lab/s3-vectors-rag/audit",
        method="POST",
        body={},
    )
    assert status == 200
    assert audit["passed"] is True
    assert audit["finding_count"] == 0

    status, inv = _req(
        f"{studio_base_url}/api/lab/s3-vectors-rag/invoke",
        method="POST",
        body={"mode": "offline", "query": "oral dose hepatic panel monitoring Day 14"},
    )
    assert status == 200
    assert inv["execution_mode"] == "real_python_lambda_handler"
    assert inv["aws_spend_usd"] == 0.0
    assert "result" in inv

    # Also test a non-Lambda lab fallback
    status, fallback = _req(
        f"{studio_base_url}/api/lab/s3-tables-lakehouse/invoke",
        method="POST",
        body={},
    )
    assert status == 200
    assert fallback["execution_mode"] == "real_python_offline_engine"
    assert fallback["result"]["summary"]["passed"] is True


def test_studio_rejects_unknown_and_traversal_slugs(studio_base_url: str) -> None:
    status, body = _req(f"{studio_base_url}/api/lab/does-not-exist/artifacts")
    assert status == 404
    assert "error" in body

    status, body = _req(f"{studio_base_url}/api/lab/..%2Ftools/artifacts")
    assert status == 404
