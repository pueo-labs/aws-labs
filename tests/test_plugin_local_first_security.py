"""Offline local-first plugin, pinned external MCP policy, and distributed bundle security tests (#36)."""

from __future__ import annotations

import copy
import json
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path
from unittest.mock import Mock

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import aws_labs_mcp as mcp_server
from tools import plugin_verify as verifier

SAMPLE_SHA256 = "a" * 64


def _reviewed_pinned_package_policy() -> dict:
    return {
        "schema_version": 1,
        "default_enabled": False,
        "auto_discover_allowed": False,
        "require_explicit_selection": True,
        "require_explicit_approval": True,
        "profiles": {
            "aws-pricing-mcp": {
                "transport": "stdio",
                "artifact_kind": "pinned-package",
                "package": "awslabs.aws-pricing-mcp-server",
                "pinned_version": "1.2.3",
                "artifact_sha256": SAMPLE_SHA256,
                "command": "/opt/aws-labs-external/bin/python3",
                "args": ["-I", "-m", "awslabs.aws_pricing_mcp_server"],
                "allowed_hosts": ["pricing.us-east-1.amazonaws.com"],
                "allow_aws_credentials": False,
                "requires_explicit_selection": True,
                "approval_state": "operator_approved",
            }
        },
    }


def _safe_child_env() -> dict[str, str]:
    return {
        "PATH": "/usr/bin:/bin",
        "AWS_EC2_METADATA_DISABLED": "true",
        "AWS_CONFIG_FILE": "/dev/null",
        "AWS_SHARED_CREDENTIALS_FILE": "/dev/null",
        "PYTHONNOUSERSITE": "1",
    }


def test_default_repository_manifests_pass_local_first_verifier():
    result = verifier.verify_manifests(REPO_ROOT)
    assert result["passed"] is True, result
    assert result["error_count"] == 0
    assert len(result["checked_manifests"]) == 5


def test_approved_executable_resolution_from_install_root_and_unrelated_cwd(tmp_path):
    manifest = json.loads((REPO_ROOT / ".mcp.json").read_text(encoding="utf-8"))
    unrelated = tmp_path / "outside-cwd"
    unrelated.mkdir()

    from_repo = verifier.resolve_approved_executable(
        manifest,
        install_root=REPO_ROOT,
        working_dir=REPO_ROOT,
        which_fn=lambda cmd: sys.executable if cmd == "python3" else None,
    )
    assert from_repo["ok"] is True
    assert from_repo["cwd_matches_install_root"] is True

    from_unrelated = verifier.resolve_approved_executable(
        manifest,
        install_root=REPO_ROOT,
        working_dir=unrelated,
        which_fn=lambda cmd: sys.executable if cmd == "python3" else None,
    )
    assert from_unrelated["ok"] is True
    assert from_unrelated["cwd_matches_install_root"] is False
    assert from_unrelated["cwd_relative_script_exists"] is False
    assert Path(from_unrelated["resolved_script"]).is_file()


@pytest.mark.parametrize(
    ("mutator", "expected_code"),
    [
        (lambda m: m["mcpServers"]["aws-labs-local"].update({"command": "npx", "args": ["-y", "pkg@latest"]}), "implicit_runner_forbidden:npx"),
        (lambda m: m["mcpServers"]["aws-labs-local"].update({"command": "uvx", "args": ["awslabs.aws-pricing-mcp-server@latest"]}), "implicit_runner_forbidden:uvx"),
        (lambda m: m["mcpServers"]["aws-labs-local"].update({"args": ["-I", "tools/absent_server.py"]}), "absent_local_tool"),
        (lambda m: m["mcpServers"]["aws-labs-local"].update({"args": ["-I", "../escape.py"]}), "script_path_escapes_install_root"),
        (lambda m: m["mcpServers"]["aws-labs-local"].update({"args": ["tools/aws_labs_mcp.py"]}), "isolated_python_flag_required"),
    ],
)
def test_executable_resolution_rejects_planted_negative_controls(tmp_path, mutator, expected_code):
    manifest = json.loads((REPO_ROOT / ".mcp.json").read_text(encoding="utf-8"))
    mutator(manifest)
    res = verifier.resolve_approved_executable(
        manifest,
        install_root=REPO_ROOT,
        working_dir=tmp_path,
        which_fn=lambda cmd: "/usr/bin/" + cmd,
    )
    assert res["ok"] is False
    assert any(expected_code in err for err in res["errors"]), res["errors"]


def test_executable_resolution_fails_closed_when_executable_absent(tmp_path):
    manifest = json.loads((REPO_ROOT / ".mcp.json").read_text(encoding="utf-8"))
    res = verifier.resolve_approved_executable(
        manifest,
        install_root=REPO_ROOT,
        working_dir=tmp_path,
        which_fn=lambda _: None,
    )
    assert res["ok"] is False
    assert "executable_not_found:python3" in res["errors"]


def test_checked_in_external_profiles_stay_unapproved_and_fail_closed():
    policy = json.loads((REPO_ROOT / "policies" / "mcp_external_profiles.json").read_text(encoding="utf-8"))
    for name, expected_host in (
        ("aws-knowledge-mcp", "knowledge-mcp.global.api.aws"),
        ("aws-pricing-mcp", "pricing.us-east-1.amazonaws.com"),
        ("aws-iac-mcp", "docs.aws.amazon.com"),
    ):
        res = verifier.evaluate_external_profile_request(
            policy,
            profile_name=name,
            selected_profiles=[name],
            approved_profiles=[name],
            expected_host=expected_host,
            child_env=_safe_child_env(),
        )
        assert res["approved"] is False, f"{name} must not ship pre-approved"
        assert any(r.startswith("profile_not_approved:") for r in res["reasons"]), res


def test_operator_reviewed_pinned_external_profile_requires_every_guard():
    policy = _reviewed_pinned_package_policy()
    ok = verifier.evaluate_external_profile_request(
        policy,
        profile_name="aws-pricing-mcp",
        selected_profiles=["aws-pricing-mcp"],
        approved_profiles=["aws-pricing-mcp"],
        expected_host="pricing.us-east-1.amazonaws.com",
        child_env=_safe_child_env(),
    )
    assert ok == {"approved": True, "profile": "aws-pricing-mcp", "reasons": []}


@pytest.mark.parametrize(
    ("mutate_policy", "selected", "approved", "host", "extra_env", "expected_reason"),
    [
        (lambda p: None, [], ["aws-pricing-mcp"], "pricing.us-east-1.amazonaws.com", {}, "not_explicitly_selected"),
        (lambda p: None, ["aws-pricing-mcp"], [], "pricing.us-east-1.amazonaws.com", {}, "not_explicitly_approved"),
        (
            lambda p: p["profiles"]["aws-pricing-mcp"].update({"pinned_version": "@latest"}),
            ["aws-pricing-mcp"],
            ["aws-pricing-mcp"],
            "pricing.us-east-1.amazonaws.com",
            {},
            "mutable_or_unpinned_version",
        ),
        (
            lambda p: p["profiles"]["aws-pricing-mcp"].update({"command": "uvx"}),
            ["aws-pricing-mcp"],
            ["aws-pricing-mcp"],
            "pricing.us-east-1.amazonaws.com",
            {},
            "implicit_runner_forbidden:uvx",
        ),
        (
            lambda p: p["profiles"]["aws-pricing-mcp"].update({"artifact_sha256": "not-a-digest"}),
            ["aws-pricing-mcp"],
            ["aws-pricing-mcp"],
            "pricing.us-east-1.amazonaws.com",
            {},
            "invalid_or_missing_sha256",
        ),
        (
            lambda p: None,
            ["aws-pricing-mcp"],
            ["aws-pricing-mcp"],
            "evil.example.com",
            {},
            "unapproved_destination_host",
        ),
        (
            lambda p: None,
            ["aws-pricing-mcp"],
            ["aws-pricing-mcp"],
            "pricing.us-east-1.amazonaws.com",
            {"AWS_ACCESS_KEY_ID": "AKIA_SYNTHETIC"},
            "forbidden_credential_env:AWS_ACCESS_KEY_ID",
        ),
        (
            lambda p: None,
            ["aws-pricing-mcp"],
            ["aws-pricing-mcp"],
            "pricing.us-east-1.amazonaws.com",
            {"GH_TOKEN": "ghp_synthetic"},
            "forbidden_credential_env:GH_TOKEN",
        ),
        (
            lambda p: p["profiles"]["aws-pricing-mcp"].update({"allow_aws_credentials": True}),
            ["aws-pricing-mcp"],
            ["aws-pricing-mcp"],
            "pricing.us-east-1.amazonaws.com",
            {},
            "aws_credentials_forbidden",
        ),
    ],
)
def test_external_profile_planted_negative_controls_fail_closed(
    mutate_policy, selected, approved, host, extra_env, expected_reason
):
    policy = copy.deepcopy(_reviewed_pinned_package_policy())
    mutate_policy(policy)
    env = _safe_child_env()
    env.update(extra_env)
    res = verifier.evaluate_external_profile_request(
        policy,
        profile_name="aws-pricing-mcp",
        selected_profiles=selected,
        approved_profiles=approved,
        expected_host=host,
        child_env=env,
    )
    assert res["approved"] is False
    assert expected_reason in res["reasons"], res["reasons"]


def test_mcp_protocol_version_negotiation_and_stdout_pollution_isolation(monkeypatch, capsys):
    # Supports both MCP 2026-07-28 and 2024-11-05, falling back cleanly on unknown versions.
    r_new = mcp_server.handle_jsonrpc({"id": 1, "method": "initialize", "params": {"protocolVersion": "2026-07-28"}})
    assert r_new["result"]["protocolVersion"] == "2026-07-28"
    r_old = mcp_server.handle_jsonrpc({"id": 2, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})
    assert r_old["result"]["protocolVersion"] == "2024-11-05"
    r_fallback = mcp_server.handle_jsonrpc({"id": 3, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}})
    assert r_fallback["result"]["protocolVersion"] == "2024-11-05"

    # Planted negative control: an in-process tool printing diagnostics to stdout must be redirected to stderr.
    def noisy_dispatch(name, arguments):
        print("UNEXPECTED_DIAGNOSTIC_NOISE")
        return {"ok": True, "tool": name}

    monkeypatch.setattr(mcp_server, "dispatch_tool", noisy_dispatch)
    reply = mcp_server.handle_jsonrpc({"id": 4, "method": "tools/call", "params": {"name": "aws_lab_list", "arguments": {}}})
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "UNEXPECTED_DIAGNOSTIC_NOISE" in captured.err
    assert reply["result"]["isError"] is False


def test_run_py_handles_absent_executable_and_scrubs_python_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(mcp_server, "REPO_ROOT", tmp_path)
    (tmp_path / "probe.py").write_text(
        "import json, os; print(json.dumps({"
        "'nousersite': os.getenv('PYTHONNOUSERSITE'), "
        "'pip_no_index': os.getenv('PIP_NO_INDEX'), "
        "'imds': os.getenv('AWS_EC2_METADATA_DISABLED'), "
        "'proxy': os.getenv('HTTPS_PROXY')}))"
    )
    ok = mcp_server._run_py("probe.py", [])
    assert ok["data"] == {"nousersite": "1", "pip_no_index": "1", "imds": "true", "proxy": ""}

    monkeypatch.setattr(mcp_server.sys, "executable", str(tmp_path / "missing-python-bin"))
    absent = mcp_server._run_py("probe.py", [])
    assert absent == {"error": "Local tool unavailable"}


def test_distributed_bundle_verification_offline_out_of_tree(monkeypatch):
    monkeypatch.setattr(socket, "create_connection", Mock(side_effect=AssertionError("Network egress blocked")))
    monkeypatch.setattr(urllib.request, "urlopen", Mock(side_effect=AssertionError("Network egress blocked")))
    report = verifier.verify_distributed_bundle(REPO_ROOT)
    assert report["passed"] is True, report
    assert all(report["checks"].values()), report["checks"]


def test_plugin_verify_cli_entrypoints_offline():
    manifest_proc = subprocess.run(
        [sys.executable, "-I", str(REPO_ROOT / "tools" / "plugin_verify.py"), "verify-manifests"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(manifest_proc.stdout)["passed"] is True

    refused_proc = subprocess.run(
        [
            sys.executable,
            "-I",
            str(REPO_ROOT / "tools" / "plugin_verify.py"),
            "validate-external-profile",
            "--profile",
            "aws-pricing-mcp",
            "--select",
            "aws-pricing-mcp",
            "--approve-external",
            "aws-pricing-mcp",
            "--expected-host",
            "pricing.us-east-1.amazonaws.com",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused_proc.returncode == 1
    assert json.loads(refused_proc.stdout)["approved"] is False
