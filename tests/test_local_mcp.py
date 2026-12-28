"""Offline MCP policy and process-boundary regression tests."""

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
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


def _clean_profile_env(home: str) -> dict[str, str]:
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "PATH") if k in os.environ}
    env.update(
        HOME=home,
        USERPROFILE=home,
        TMPDIR=home,
        TEMP=home,
        TMP=home,
        AWS_EC2_METADATA_DISABLED="true",
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
        AWS_DEFAULT_REGION="us-west-2",
    )
    return env


def test_plugin_and_marketplace_manifests_local_first_schema():
    semver_re = re.compile(r"^\d+\.\d+\.\d+$")
    manifest_paths = [
        server.REPO_ROOT / ".mcp.json",
        server.REPO_ROOT / ".claude-plugin" / "plugin.json",
        server.REPO_ROOT / ".claude-plugin" / "marketplace.json",
        server.REPO_ROOT / ".agents" / "plugins" / "aws-labs-research" / "plugin.json",
    ]
    for path in manifest_paths:
        raw = path.read_text(encoding="utf-8")
        assert "@latest" not in raw, f"Mutable @latest dependency found in {path}"
        assert "npx" not in raw and "uvx" not in raw, f"Implicit package runner found in {path}"
        assert "knowledge-mcp.global.api.aws" not in raw, f"External MCP endpoint found in {path}"

    mcp_manifest = json.loads((server.REPO_ROOT / ".mcp.json").read_text(encoding="utf-8"))
    assert list(mcp_manifest["mcpServers"]) == ["aws-labs-local"]
    script_path = (server.REPO_ROOT / mcp_manifest["mcpServers"]["aws-labs-local"]["args"][-1]).resolve()
    assert script_path.is_relative_to(server.REPO_ROOT) and script_path.is_file()

    cc_plugin_path = server.REPO_ROOT / ".claude-plugin" / "plugin.json"
    cc_plugin = json.loads(cc_plugin_path.read_text(encoding="utf-8"))
    assert semver_re.match(cc_plugin["version"])
    cc_skills = (cc_plugin_path.parent / cc_plugin["skills"]).resolve()
    cc_mcp = (cc_plugin_path.parent / cc_plugin["mcpServers"]).resolve()
    assert cc_skills == (server.REPO_ROOT / ".agents" / "skills").resolve()
    assert cc_mcp == (server.REPO_ROOT / ".mcp.json").resolve()

    marketplace = json.loads((server.REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert semver_re.match(marketplace["metadata"]["version"])
    assert marketplace["plugins"]
    for plugin in marketplace["plugins"]:
        src = (server.REPO_ROOT / plugin["source"]).resolve()
        assert src.is_relative_to(server.REPO_ROOT)
        assert (src / "plugin.json").is_file()

    ag_plugin_path = server.REPO_ROOT / ".agents" / "plugins" / "aws-labs-research" / "plugin.json"
    ag_plugin = json.loads(ag_plugin_path.read_text(encoding="utf-8"))
    assert semver_re.match(ag_plugin["version"])
    assert "mcpServers" not in ag_plugin
    assert len(ag_plugin["skills"]) == 7
    for rel in ag_plugin["skills"]:
        skill_md = (ag_plugin_path.parent / rel / "SKILL.md").resolve()
        assert skill_md.is_relative_to(server.REPO_ROOT) and skill_md.is_file()


def test_offline_cli_vs_mcp_parity_with_network_blocked(monkeypatch):
    monkeypatch.setattr(socket, "create_connection", Mock(side_effect=AssertionError("Network egress blocked")))
    monkeypatch.setattr(urllib.request, "urlopen", Mock(side_effect=AssertionError("Network egress blocked")))

    fixture_rel = "tests/fixtures/whats_new_sample.xml"
    fixture_abs = (server.REPO_ROOT / fixture_rel).resolve()
    assert fixture_abs.is_file()

    with tempfile.TemporaryDirectory() as home:
        env = _clean_profile_env(home)

        # 1. aws_boto3_operation_lookup vs tools/aws_docs.py api-ref
        mcp_boto = server.dispatch_tool(
            "aws_boto3_operation_lookup",
            {"service": "s3vectors", "operation": "QueryVectors"},
        )
        cli_boto_proc = subprocess.run(
            [sys.executable, "-I", str(server.REPO_ROOT / "tools" / "aws_docs.py"), "api-ref", "s3vectors", "QueryVectors"],
            cwd=server.REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        cli_boto = json.loads(cli_boto_proc.stdout)
        assert mcp_boto["service"] == cli_boto["service"] == "s3vectors"
        assert mcp_boto["operation"] == cli_boto["operation"] == "QueryVectors"
        assert mcp_boto["input_required"] == cli_boto["input_required"]
        assert set(mcp_boto["input_members"]) == set(cli_boto["input_members"])
        assert mcp_boto["output_members"] == cli_boto["output_members"]

        # 2. aws_lab_list vs tools/lab_ctl.py list
        mcp_labs = server.dispatch_tool("aws_lab_list", {})
        cli_labs_proc = subprocess.run(
            [sys.executable, "-I", str(server.REPO_ROOT / "tools" / "lab_ctl.py"), "list"],
            cwd=server.REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        cli_labs = json.loads(cli_labs_proc.stdout)
        assert mcp_labs["exit_code"] == 0
        assert mcp_labs["data"]["count"] == cli_labs["count"] == 23
        assert [item["slug"] for item in mcp_labs["data"]["labs"]] == [item["slug"] for item in cli_labs["labs"]]

        # 3. aws_whats_new_data_ai vs tools/aws_research.py whats-new --offline-xml
        mcp_rss = server.dispatch_tool("aws_whats_new_data_ai", {"offline_xml": fixture_rel, "limit": 5})
        cli_rss_proc = subprocess.run(
            [
                sys.executable,
                "-I",
                str(server.REPO_ROOT / "tools" / "aws_research.py"),
                "whats-new",
                "--topic",
                "data-ai",
                "--limit",
                "5",
                "--offline-xml",
                str(fixture_abs),
            ],
            cwd=server.REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        cli_rss = json.loads(cli_rss_proc.stdout)
        assert mcp_rss["exit_code"] == 0
        assert mcp_rss["data"]["count"] == cli_rss["count"] == 2
        assert mcp_rss["data"]["items"] == cli_rss["items"]

        # 4. Missing fixture emits clear local error with zero network calls
        missing_res = server.dispatch_tool("aws_whats_new_data_ai", {"offline_xml": "tests/fixtures/missing.xml"})
        assert "error" in missing_res
        assert "fixture" in missing_res["error"].lower()


def test_clean_profile_stdio_discovery_and_missing_fixture_error():
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "aws_boto3_operation_lookup", "arguments": {"service": "s3", "operation": "GetObject"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "aws_whats_new_data_ai",
                "arguments": {"offline_xml": "tests/fixtures/whats_new_sample.xml", "limit": 5},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "aws_whats_new_data_ai",
                "arguments": {"offline_xml": "tests/fixtures/missing.xml"},
            },
        },
    ]
    with tempfile.TemporaryDirectory() as home:
        proc = subprocess.run(
            [sys.executable, "-I", str(Path("tools") / "aws_labs_mcp.py")],
            cwd=server.REPO_ROOT,
            env=_clean_profile_env(home),
            input="\n".join(json.dumps(m) for m in messages) + "\n",
            capture_output=True,
            text=True,
            check=True,
        )
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    replies = {resp["id"]: resp for resp in (json.loads(line) for line in lines)}
    assert "Starting aws-labs-research-mcp over stdio" in proc.stderr
    assert len(replies[2]["result"]["tools"]) == 13
    assert replies[3]["result"]["isError"] is False
    assert "Bucket" in json.loads(replies[3]["result"]["content"][0]["text"])["input_required"]
    assert replies[4]["result"]["isError"] is False
    assert json.loads(replies[4]["result"]["content"][0]["text"])["data"]["count"] == 2
    assert replies[5]["result"]["isError"] is True
    assert "fixture" in json.loads(replies[5]["result"]["content"][0]["text"])["error"].lower()
