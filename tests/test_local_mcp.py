"""Offline MCP policy and process-boundary regression tests."""

import json
import socket
from unittest.mock import Mock

import pytest

from tools import aws_labs_mcp as server


def test_discovery_only_exposes_local_tools():
    manifest = json.loads((server.REPO_ROOT / ".mcp.json").read_text(encoding="utf-8"))
    servers = manifest["mcpServers"]
    assert list(servers) == ["aws-labs-local"]
    local = servers["aws-labs-local"]
    assert local["command"] == "python3"
    assert local["args"] == ["-I", "tools/aws_labs_mcp.py"]
    assert set(local) == {"description", "command", "args"}


def test_offline_inspection_never_constructs_a_client(monkeypatch):
    import boto3

    monkeypatch.setattr(boto3, "Session", Mock(side_effect=AssertionError("AWS client requested")))
    monkeypatch.setattr(socket, "create_connection", Mock(side_effect=AssertionError("Network requested")))
    assert "error" in server._boto3_lookup("nonexistent")
    assert "error" in server._boto3_lookup("s3", "unknown")
    assert "ListBuckets" in server._boto3_lookup("s3")["operations"]
    assert "Bucket" in server._boto3_lookup("s3", "GetObject")["input_required"]


def test_fixture_required_and_flags_denied(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    run = Mock(return_value={"exit_code": 0})
    monkeypatch.setattr(server, "_run_py", run)
    tool = "aws_whats_new_data_ai"
    for args in (
        {},
        {"offline_xml": "absent.xml"},
        {"offline_xml": "../out.xml"},
        {"limit": 101},
        {"limit": True},
        {"offline_xml": "note.txt"},
    ):
        assert "error" in server.dispatch_tool(tool, args)
    assert "error" in server.dispatch_tool("aws_docs_and_regional_check", {"query": "--fetch"})
    run.assert_not_called()
    (tmp_path / "sample.xml").write_text("<rss/>")
    server.dispatch_tool(tool, {"offline_xml": "sample.xml"})
    assert run.call_args.args[1][-2:] == ["--offline-xml", str((tmp_path / "sample.xml").resolve())]


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("import time; time.sleep(4)", "timed out"),
        ("print('a'*5000)", "output limit"),
        ("print('bad')", "invalid JSON"),
        ("import sys; print('sensitive', file=sys.stderr); sys.exit(3)", "failed"),
    ],
)
def test_child_failure_is_bounded_and_redacted(monkeypatch, tmp_path, source, message):
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(server, "MAX_OUTPUT", 256)
    # Only the timeout case should race the clock. On a busy Windows host
    # interpreter startup alone can otherwise mask the error under test.
    if message == "timed out":
        monkeypatch.setattr(server, "CHILD_TIMEOUT", 1)
    (tmp_path / "helper.py").write_text(source)
    result = server._run_py("helper.py", [])
    assert message in result["error"]
    assert "sensitive" not in str(result)


def test_child_does_not_inherit_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "REPO_ROOT", tmp_path)
    monkeypatch.setenv("AWS_PROFILE", "synthetic")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "synthetic")
    monkeypatch.setenv("GH_TOKEN", "synthetic")
    (tmp_path / "helper.py").write_text(
        "import os,json,sys\n"
        "print(json.dumps([os.getenv(k) for k in ['AWS_PROFILE','AWS_ACCESS_KEY_ID','GH_TOKEN',"
        "'AWS_EC2_METADATA_DISABLED']] + [sys.stdin.read()]))"
    )
    assert server._run_py("helper.py", [])["data"] == [None, None, None, "true", ""]
    assert "error" in server._run_py("missing.py", [])


def test_tool_error_is_generic(monkeypatch, caplog):
    monkeypatch.setattr(server, "dispatch_tool", Mock(side_effect=RuntimeError("synthetic-marker")))
    reply = server.handle_jsonrpc({"id": 1, "method": "tools/call", "params": {"name": "test"}})
    assert reply["result"]["isError"]
    assert "synthetic-marker" not in str(reply) + caplog.text

def test_local_routing(monkeypatch):
    run = Mock(return_value={"exit_code": 0, "data": {}})
    monkeypatch.setattr(server, "_run_py", run)
    for name, args in [
        ("aws_cfn_schema_lookup", {"search": "S3"}),
        ("aws_cfn_schema_lookup", {"resource_type": "AWS::S3::Bucket"}),
        ("aws_policy_and_cost_scan", {"lab": "s3-vectors-rag"}),
        ("aws_lab_validate_offline", {"lab": "s3-vectors-rag"}),
        ("aws_lab_list", {}),
        ("aws_docs_and_regional_check", {"query": "data"}),
        ("aws_docs_and_regional_check", {"action": "regional-matrix"}),
        ("aws_docs_and_regional_check", {"action": "api-ref", "operation": "ListTables"}),
        ("aws_docs_and_regional_check", {"action": "waf-checklist"}),
        ("aws_radar_diff_and_price_drift", {}),
    ]:
        run.reset_mock()
        assert "error" not in server.dispatch_tool(name, args)
        assert run.called
        for call in run.call_args_list:
            assert {"--fetch", "--live-index"}.isdisjoint(call.args[1])
    run.return_value = {"error": "failed"}
    assert "error" in server.dispatch_tool("aws_radar_diff_and_price_drift", {})
    assert "operations" in server.dispatch_tool("aws_boto3_operation_lookup", {"service": "s3"})


def test_invalid_requests(monkeypatch):
    run = Mock()
    monkeypatch.setattr(server, "_run_py", run)
    for name, args in [
        ("aws_policy_and_cost_scan", {"lab": "/"}),
        ("aws_lab_validate_offline", {"lab": "/"}),
        ("aws_lab_validate_offline", {"lab": "missing-lab"}),
        ("aws_lab_validate_offline", {"lab": "ok", "run_id": "/"}),
        ("aws_cfn_dependency_graph", {"lab": "/"}),
        ("aws_cfn_dependency_graph", {"lab": "missing-lab"}),
        ("aws_docs_and_regional_check", {"action": "missing"}),
        ("aws_lab_list", {"live": True}),
        ("aws_boto3_operation_lookup", {}),
        ("unknown", {}),
    ]:
        assert "error" in server.dispatch_tool(name, args)
    run.assert_not_called()


def test_stdio_recovers_after_invalid_requests(monkeypatch, capsys):
    import io

    messages = [
        [], {"params": []}, {"method": "notifications/initialized"}, {"method": "initialize"},
        {"method": "unknown"}, {"method": "tools/call", "params": {"name": "aws_lab_list", "arguments": []}},
        {"method": "tools/list", "id": 42},
    ]
    monkeypatch.setattr(server.sys, "stdin", io.StringIO("\n{\n" + "\n".join(map(json.dumps, messages))))
    assert server.main() == 0
    replies = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["error"]["code"] for r in replies if "error" in r] == [-32700, -32600, -32602, -32601]
    assert replies[-2]["result"]["isError"]
    assert replies[-1]["id"] == 42
    assert replies[-1]["result"]["tools"] == server.TOOLS_SPEC
