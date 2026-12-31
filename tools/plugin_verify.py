#!/usr/bin/env python3
"""Offline verifier for local-first agent plugins, pinned external MCP profiles, and staged bundles.

Zero AWS credentials, zero network egress, and zero external dependencies.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parent.parent
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
EXACT_VERSION_RE = re.compile(r"^[0-9]+(?:\.[0-9]+){1,3}(?:(?:a|b|rc|post)[0-9]+)?$")
SHA256_RE = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")
IMPLICIT_RUNNERS = frozenset({"npx", "uvx", "bunx", "pnpx", "pipx"})
MUTABLE_TAGS = frozenset({"@latest", "latest", "main", "master", "head", "nightly"})
APPROVED_LOCAL_INTERPRETERS = frozenset({"python3", "python"})
FORBIDDEN_ENV_PREFIXES = ("AWS_", "GH_", "GITHUB_", "OPENAI_", "ANTHROPIC_", "GOOGLE_", "AZURE_")
ALLOWED_SAFE_AWS_ENV = frozenset(
    {
        "AWS_EC2_METADATA_DISABLED",
        "AWS_CONFIG_FILE",
        "AWS_SHARED_CREDENTIALS_FILE",
        "AWS_DEFAULT_REGION",
    }
)


def _clean_profile_env(home: str) -> dict[str, str]:
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "PATH") if k in os.environ}
    env.update(
        HOME=home,
        USERPROFILE=home,
        TMPDIR=home,
        TEMP=home,
        TMP=home,
        PYTHONNOUSERSITE="1",
        PIP_NO_INDEX="1",
        NO_PROXY="*",
        HTTP_PROXY="",
        HTTPS_PROXY="",
        AWS_EC2_METADATA_DISABLED="true",
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
        AWS_DEFAULT_REGION="us-west-2",
    )
    return env


def _executable_basename(command: str) -> str:
    base = Path(command).name.lower()
    if base.endswith(".exe"):
        base = base[:-4]
    return base


def _contains_mutable_token(value: str) -> bool:
    lowered = value.lower()
    if "@latest" in lowered or any(sym in lowered for sym in ("*", ">=", "<=", "^", "~")):
        return True
    tokens = re.split(r"[\s=/:@]+", lowered)
    return any(tok in MUTABLE_TAGS for tok in tokens if tok)


def resolve_approved_executable(
    manifest: dict[str, Any],
    *,
    install_root: Path,
    working_dir: Path,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> dict[str, Any]:
    """Validate and resolve the local MCP server command and script from install root and cwd."""
    errors: list[str] = []
    servers = manifest.get("mcpServers")
    if not isinstance(servers, dict) or list(servers) != ["aws-labs-local"]:
        return {
            "ok": False,
            "errors": ["default_manifest_must_expose_only_aws_labs_local"],
            "install_root": str(install_root),
            "working_dir": str(working_dir),
        }

    entry = servers["aws-labs-local"]
    command = entry.get("command")
    args = entry.get("args")
    if not isinstance(command, str) or not command.strip():
        errors.append("missing_command")
        return {"ok": False, "errors": errors}
    if not isinstance(args, list) or not args or not all(isinstance(a, str) for a in args):
        errors.append("invalid_args")
        return {"ok": False, "errors": errors}

    base = _executable_basename(command)
    if base in IMPLICIT_RUNNERS:
        errors.append(f"implicit_runner_forbidden:{base}")
    elif base not in APPROVED_LOCAL_INTERPRETERS:
        errors.append(f"unapproved_local_executable:{base}")

    for arg in args:
        if _contains_mutable_token(arg):
            errors.append(f"mutable_arg_forbidden:{arg}")

    if "-I" not in args:
        errors.append("isolated_python_flag_required")

    resolved_exe = which_fn(command)
    if not resolved_exe:
        errors.append(f"executable_not_found:{command}")

    script_arg = args[-1]
    if Path(script_arg).is_absolute():
        errors.append("script_path_must_be_relative")
        resolved_script = Path(script_arg)
    else:
        resolved_script = (install_root / script_arg).resolve()
        if not resolved_script.is_relative_to(install_root.resolve()):
            errors.append("script_path_escapes_install_root")
        elif not resolved_script.is_file():
            errors.append(f"absent_local_tool:{script_arg}")

    cwd_matches_install = working_dir.resolve() == install_root.resolve()
    cwd_script_exists = (working_dir / script_arg).resolve().is_file() if not Path(script_arg).is_absolute() else False

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "command": command,
        "resolved_executable": resolved_exe,
        "script_arg": script_arg,
        "resolved_script": str(resolved_script),
        "install_root": str(install_root.resolve()),
        "working_dir": str(working_dir.resolve()),
        "cwd_matches_install_root": cwd_matches_install,
        "cwd_relative_script_exists": cwd_script_exists,
    }


def verify_manifests(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    """Validate all plugin, marketplace, default MCP, and optional external policy manifests."""
    errors: list[str] = []
    manifest_files = {
        "mcp": repo_root / ".mcp.json",
        "plugin_root": repo_root / ".claude-plugin" / "plugin.json",
        "marketplace": repo_root / ".claude-plugin" / "marketplace.json",
        "agent_plugin": repo_root / ".agents" / "plugins" / "aws-labs-research" / "plugin.json",
        "external_policy": repo_root / "policies" / "mcp_external_profiles.json",
    }

    loaded: dict[str, Any] = {}
    for label, path in manifest_files.items():
        if not path.is_file():
            errors.append(f"missing_manifest:{label}")
            continue
        raw = path.read_text(encoding="utf-8")
        if label != "external_policy":
            if "@latest" in raw.lower():
                errors.append(f"mutable_latest_in_{label}")
            for runner in IMPLICIT_RUNNERS:
                if re.search(rf"\b{runner}\b", raw):
                    errors.append(f"implicit_runner_{runner}_in_{label}")
            if "knowledge-mcp.global.api.aws" in raw:
                errors.append(f"external_endpoint_in_{label}")
        try:
            loaded[label] = json.loads(raw)
        except json.JSONDecodeError as exc:
            errors.append(f"invalid_json:{label}:{exc}")

    if "mcp" in loaded:
        mcp = loaded["mcp"]
        servers = mcp.get("mcpServers")
        if not isinstance(servers, dict) or list(servers) != ["aws-labs-local"]:
            errors.append("mcp_must_register_only_aws_labs_local")
        else:
            local = servers["aws-labs-local"]
            if local.get("command") != "python3" or local.get("args") != ["-I", "tools/aws_labs_mcp.py"]:
                errors.append("mcp_local_entry_mismatch")
            res = resolve_approved_executable(
                mcp,
                install_root=repo_root,
                working_dir=repo_root,
                which_fn=lambda cmd: sys.executable if cmd in APPROVED_LOCAL_INTERPRETERS else shutil.which(cmd),
            )
            if not res["ok"]:
                errors.extend(res["errors"])

    if "plugin_root" in loaded:
        plugin = loaded["plugin_root"]
        if not SEMVER_RE.match(str(plugin.get("version", ""))):
            errors.append("invalid_semver:plugin_root")
        plugin_dir = manifest_files["plugin_root"].parent
        skills_rel = plugin.get("skills", "")
        mcp_rel = plugin.get("mcpServers", "")
        if (plugin_dir / str(skills_rel)).resolve() != (repo_root / ".agents" / "skills").resolve():
            errors.append("plugin_root_skills_path_mismatch")
        if (plugin_dir / str(mcp_rel)).resolve() != (repo_root / ".mcp.json").resolve():
            errors.append("plugin_root_mcp_path_mismatch")

    if "marketplace" in loaded:
        mk = loaded["marketplace"]
        if not SEMVER_RE.match(str(mk.get("metadata", {}).get("version", ""))):
            errors.append("invalid_semver:marketplace")
        plugins = mk.get("plugins")
        if not isinstance(plugins, list) or not plugins:
            errors.append("marketplace_missing_plugins")
        else:
            for item in plugins:
                src = (repo_root / str(item.get("source", ""))).resolve()
                if not src.is_relative_to(repo_root.resolve()) or not (src / "plugin.json").is_file():
                    errors.append(f"marketplace_invalid_source:{item.get('name')}")

    if "agent_plugin" in loaded:
        ag = loaded["agent_plugin"]
        if not SEMVER_RE.match(str(ag.get("version", ""))):
            errors.append("invalid_semver:agent_plugin")
        if "mcpServers" in ag:
            errors.append("agent_plugin_must_not_auto_register_mcp")
        skills = ag.get("skills", [])
        if not isinstance(skills, list) or len(skills) != 7:
            errors.append("agent_plugin_must_register_7_skills")
        else:
            ag_dir = manifest_files["agent_plugin"].parent
            for rel in skills:
                skill_md = (ag_dir / str(rel) / "SKILL.md").resolve()
                if not skill_md.is_relative_to(repo_root.resolve()) or not skill_md.is_file():
                    errors.append(f"agent_plugin_missing_skill:{rel}")

    if "external_policy" in loaded:
        ext = loaded["external_policy"]
        if ext.get("schema_version") != 1:
            errors.append("external_policy_bad_schema_version")
        if ext.get("default_enabled") is not False or ext.get("auto_discover_allowed") is not False:
            errors.append("external_policy_must_be_disabled_by_default")
        if ext.get("require_explicit_selection") is not True or ext.get("require_explicit_approval") is not True:
            errors.append("external_policy_must_require_explicit_selection_and_approval")
        profiles = ext.get("profiles")
        if not isinstance(profiles, dict) or not profiles:
            errors.append("external_policy_missing_profiles")
        else:
            for name, prof in profiles.items():
                if prof.get("approval_state") == "operator_approved":
                    errors.append(f"external_profile_must_not_ship_preapproved:{name}")
                if prof.get("allow_aws_credentials") is not False:
                    errors.append(f"external_profile_must_forbid_aws_credentials:{name}")
                if prof.get("requires_explicit_selection") is not True:
                    errors.append(f"external_profile_must_require_selection:{name}")

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
        "checked_manifests": [p.relative_to(repo_root).as_posix() for p in manifest_files.values()],
    }


def evaluate_external_profile_request(
    policy: dict[str, Any],
    *,
    profile_name: str,
    selected_profiles: list[str],
    approved_profiles: list[str],
    expected_host: str | None = None,
    child_env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Fail-closed policy gate for explicitly selecting and approving an optional external MCP server."""
    reasons: list[str] = []
    if policy.get("default_enabled") is not False:
        reasons.append("policy_default_enabled_forbidden")
    if policy.get("auto_discover_allowed") is not False:
        reasons.append("policy_auto_discover_forbidden")

    profiles = policy.get("profiles", {})
    if not isinstance(profiles, dict) or profile_name not in profiles:
        return {"approved": False, "profile": profile_name, "reasons": ["unknown_external_profile"]}

    profile = profiles[profile_name]
    if profile_name not in selected_profiles:
        reasons.append("not_explicitly_selected")
    if profile_name not in approved_profiles:
        reasons.append("not_explicitly_approved")
    if profile.get("approval_state") != "operator_approved":
        reasons.append(f"profile_not_approved:{profile.get('approval_state')}")
    if profile.get("allow_aws_credentials") is not False:
        reasons.append("aws_credentials_forbidden")

    command = profile.get("command")
    args = profile.get("args") or []
    if command is not None:
        if not isinstance(command, str) or not command.strip():
            reasons.append("invalid_command")
        elif _executable_basename(command) in IMPLICIT_RUNNERS:
            reasons.append(f"implicit_runner_forbidden:{_executable_basename(command)}")
    for arg in args:
        if not isinstance(arg, str) or _contains_mutable_token(arg):
            reasons.append(f"mutable_arg_forbidden:{arg}")

    artifact_kind = profile.get("artifact_kind")
    allowed_hosts = profile.get("allowed_hosts") or []
    if not isinstance(allowed_hosts, list) or not allowed_hosts or not all(isinstance(h, str) and h for h in allowed_hosts):
        reasons.append("missing_allowed_hosts")

    if artifact_kind == "pinned-package":
        version = profile.get("pinned_version")
        digest = profile.get("artifact_sha256")
        if not isinstance(version, str) or _contains_mutable_token(version) or not EXACT_VERSION_RE.match(version):
            reasons.append("mutable_or_unpinned_version")
        if not isinstance(digest, str) or not SHA256_RE.match(digest):
            reasons.append("invalid_or_missing_sha256")
        if not isinstance(command, str) or not command.strip():
            reasons.append("missing_local_command_for_pinned_package")
    elif artifact_kind == "remote-https-service":
        endpoint = profile.get("endpoint")
        parsed = urlparse(endpoint) if isinstance(endpoint, str) else None
        if not parsed or parsed.scheme != "https" or not parsed.hostname:
            reasons.append("https_endpoint_required")
        elif parsed.hostname not in allowed_hosts:
            reasons.append("endpoint_host_not_allowlisted")
        if profile.get("min_tls_version") != "1.3":
            reasons.append("tls_1_3_required")
    else:
        reasons.append(f"unsupported_artifact_kind:{artifact_kind}")

    if not expected_host or expected_host not in allowed_hosts:
        reasons.append("unapproved_destination_host")

    env_to_check = child_env if child_env is not None else {}
    for key, val in env_to_check.items():
        if key in ALLOWED_SAFE_AWS_ENV:
            continue
        if any(key.upper().startswith(prefix) for prefix in FORBIDDEN_ENV_PREFIXES) and val:
            reasons.append(f"forbidden_credential_env:{key}")
    if env_to_check.get("AWS_EC2_METADATA_DISABLED") != "true":
        reasons.append("imds_must_be_disabled")
    if env_to_check.get("PYTHONNOUSERSITE") != "1":
        reasons.append("python_no_user_site_required")

    return {
        "approved": len(reasons) == 0,
        "profile": profile_name,
        "reasons": reasons,
    }


def stage_distributed_bundle(repo_root: Path, bundle_root: Path, *, sample_xml_rel: str = "tests/fixtures/whats_new_sample.xml") -> Path:
    """Copy only distributable plugin, tool, policy, pricing, lab, and synthetic fixture files outside git."""
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".git", ".venv", ".ruff_cache")
    for rel_file in (".mcp.json",):
        dst = bundle_root / rel_file
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo_root / rel_file, dst)
    for rel_dir in (".claude-plugin", ".agents", "policies", "pricing", "shared", "tools", "labs"):
        shutil.copytree(repo_root / rel_dir, bundle_root / rel_dir, ignore=ignore)
    sample_src = (repo_root / sample_xml_rel).resolve()
    if sample_src.is_file():
        sample_dst = bundle_root / sample_xml_rel
        sample_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(sample_src, sample_dst)
    return bundle_root


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _bundle_file_digests(bundle_root: Path) -> dict[str, str]:
    digests: dict[str, str] = {}
    for file_path in sorted(p for p in bundle_root.rglob("*") if p.is_file()):
        rel = file_path.relative_to(bundle_root).as_posix()
        if rel == "BUNDLE_SHA256SUMS.json":
            continue
        digests[rel] = _sha256_file(file_path)
    return digests


def package_distributed_bundle(
    repo_root: Path,
    archive_path: Path,
    *,
    sample_xml_rel: str = "tests/fixtures/whats_new_sample.xml",
) -> dict[str, Any]:
    """Build a deterministic .tar.gz plugin bundle archive with per-file SHA-256 digests."""
    archive_path = archive_path.resolve()
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage_dir = Path(tmp) / "stage"
        stage_distributed_bundle(repo_root, stage_dir, sample_xml_rel=sample_xml_rel)
        digests = _bundle_file_digests(stage_dir)
        manifest_doc = {
            "schema_version": 1,
            "file_count": len(digests),
            "files": digests,
        }
        (stage_dir / "BUNDLE_SHA256SUMS.json").write_text(
            json.dumps(manifest_doc, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

        def _normalize_tarinfo(info: tarfile.TarInfo) -> tarfile.TarInfo:
            info.uid = 0
            info.gid = 0
            info.uname = "root"
            info.gname = "root"
            info.mtime = 0
            return info

        with tarfile.open(archive_path, "w:gz", compresslevel=6) as tf:
            for item in sorted(p for p in stage_dir.rglob("*") if p.is_file()):
                rel = item.relative_to(stage_dir).as_posix()
                tf.add(item, arcname=rel, recursive=False, filter=_normalize_tarinfo)

    return {
        "archive": str(archive_path),
        "archive_sha256": _sha256_file(archive_path),
        "file_count": len(digests),
    }


def extract_and_verify_bundle_archive(
    archive_path: Path,
    extract_dir: Path,
    *,
    expected_archive_sha256: str | None = None,
) -> dict[str, Any]:
    """Safely extract a plugin bundle archive and verify archive and per-file SHA-256 digests."""
    errors: list[str] = []
    if not archive_path.is_file():
        return {"ok": False, "errors": ["missing_bundle_archive"]}

    actual_archive_sha256 = _sha256_file(archive_path)
    if expected_archive_sha256 and actual_archive_sha256 != expected_archive_sha256:
        errors.append("archive_sha256_mismatch")

    extract_dir.mkdir(parents=True, exist_ok=True)
    extract_resolved = extract_dir.resolve()

    with tarfile.open(archive_path, "r:gz") as tf:
        members = tf.getmembers()
        for member in members:
            member_path = Path(member.name)
            if member_path.is_absolute() or ".." in member_path.parts:
                errors.append(f"unsafe_archive_path:{member.name}")
            if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                errors.append(f"unsafe_archive_member_type:{member.name}")
            target = (extract_resolved / member.name).resolve()
            if not target.is_relative_to(extract_resolved):
                errors.append(f"archive_member_escapes_root:{member.name}")
        if not errors:
            tf.extractall(extract_resolved, filter="data")

    if errors:
        return {"ok": False, "errors": errors, "archive_sha256": actual_archive_sha256}

    sums_path = extract_resolved / "BUNDLE_SHA256SUMS.json"
    if not sums_path.is_file():
        return {"ok": False, "errors": ["missing_bundle_sha256sums"], "archive_sha256": actual_archive_sha256}

    recorded = json.loads(sums_path.read_text(encoding="utf-8"))
    expected_files = recorded.get("files")
    if not isinstance(expected_files, dict) or not expected_files:
        return {"ok": False, "errors": ["invalid_bundle_sha256sums"], "archive_sha256": actual_archive_sha256}

    actual_files = _bundle_file_digests(extract_resolved)
    for rel, expected_digest in expected_files.items():
        if rel not in actual_files:
            errors.append(f"missing_extracted_file:{rel}")
        elif actual_files[rel] != expected_digest:
            errors.append(f"file_sha256_mismatch:{rel}")
    for rel in actual_files:
        if rel not in expected_files:
            errors.append(f"unexpected_extracted_file:{rel}")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "archive_sha256": actual_archive_sha256,
        "verified_files": len(actual_files),
    }


def verify_distributed_bundle(
    repo_root: Path = REPO_ROOT,
    *,
    sample_xml_rel: str = "tests/fixtures/whats_new_sample.xml",
) -> dict[str, Any]:
    """Package, digest-verify, extract outside the checkout, and verify stdio MCP + CLI parity from an unrelated cwd."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        archive_path = tmp_path / "aws-labs-research-plugin.tar.gz"
        bundle_root = tmp_path / "installed-plugin-bundle"
        unrelated_cwd = tmp_path / "unrelated-workdir"
        clean_home = tmp_path / "clean-home"
        unrelated_cwd.mkdir()
        clean_home.mkdir()

        packaged = package_distributed_bundle(repo_root, archive_path, sample_xml_rel=sample_xml_rel)
        extracted = extract_and_verify_bundle_archive(
            archive_path,
            bundle_root,
            expected_archive_sha256=packaged["archive_sha256"],
        )
        assert not (bundle_root / ".git").exists()

        manifest_check = verify_manifests(bundle_root)
        mcp_manifest = json.loads((bundle_root / ".mcp.json").read_text(encoding="utf-8"))
        exec_resolution = resolve_approved_executable(
            mcp_manifest,
            install_root=bundle_root,
            working_dir=unrelated_cwd,
            which_fn=lambda cmd: sys.executable if cmd in APPROVED_LOCAL_INTERPRETERS else shutil.which(cmd),
        )

        env = _clean_profile_env(str(clean_home))
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2026-07-28"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "aws_boto3_operation_lookup", "arguments": {"service": "s3vectors", "operation": "QueryVectors"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "aws_lab_list", "arguments": {}},
            },
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "aws_whats_new_data_ai", "arguments": {"offline_xml": sample_xml_rel, "limit": 5}},
            },
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "aws_whats_new_data_ai", "arguments": {"offline_xml": "tests/fixtures/missing.xml"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": "absent_nonexistent_tool", "arguments": {}},
            },
            {
                "jsonrpc": "2.0",
                "id": 8,
                "method": "tools/call",
                "params": {"name": "aws_cfn_schema_lookup", "arguments": {"resource_type": "AWS::S3Vectors::Index"}},
            },
        ]

        proc = subprocess.run(
            [sys.executable, "-I", exec_resolution["resolved_script"]],
            cwd=unrelated_cwd,
            env=env,
            input="\n".join(json.dumps(m) for m in messages) + "\n",
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        stdout_lines = [line for line in proc.stdout.splitlines() if line.strip()]
        replies = {resp["id"]: resp for resp in (json.loads(line) for line in stdout_lines)}

        cli_boto = json.loads(
            subprocess.check_output(
                [sys.executable, "-I", str(bundle_root / "tools" / "aws_docs.py"), "api-ref", "s3vectors", "QueryVectors"],
                cwd=unrelated_cwd,
                env=env,
                text=True,
                timeout=60,
            )
        )
        cli_rss = json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-I",
                    str(bundle_root / "tools" / "aws_research.py"),
                    "whats-new",
                    "--topic",
                    "data-ai",
                    "--limit",
                    "5",
                    "--offline-xml",
                    str(bundle_root / sample_xml_rel),
                ],
                cwd=unrelated_cwd,
                env=env,
                text=True,
                timeout=60,
            )
        )

        mcp_boto = json.loads(replies[3]["result"]["content"][0]["text"])
        mcp_labs = json.loads(replies[4]["result"]["content"][0]["text"])
        mcp_rss = json.loads(replies[5]["result"]["content"][0]["text"])
        missing_err = json.loads(replies[6]["result"]["content"][0]["text"])
        absent_err = json.loads(replies[7]["result"]["content"][0]["text"])
        mcp_cfn = json.loads(replies[8]["result"]["content"][0]["text"])

        checks = {
            "archive_digest_verified": extracted["ok"] and extracted["verified_files"] == packaged["file_count"],
            "manifest_passed": manifest_check["passed"],
            "executable_resolved_from_unrelated_cwd": exec_resolution["ok"] and not exec_resolution["cwd_matches_install_root"],
            "stderr_logged_and_stdout_pure_json": "Starting aws-labs-research-mcp over stdio" in proc.stderr and len(replies) == 8,
            "negotiated_mcp_2026_07_28": replies[1]["result"]["protocolVersion"] == "2026-07-28",
            "tool_count_13": len(replies[2]["result"]["tools"]) == 13,
            "boto3_cli_parity": (
                replies[3]["result"]["isError"] is False
                and mcp_boto["input_required"] == cli_boto["input_required"]
                and set(mcp_boto["input_members"]) == set(cli_boto["input_members"])
                and mcp_boto["output_members"] == cli_boto["output_members"]
            ),
            "lab_list_count_23": replies[4]["result"]["isError"] is False and mcp_labs["data"]["count"] == 23,
            "synthetic_rss_cli_parity": (
                replies[5]["result"]["isError"] is False
                and mcp_rss["data"]["count"] == cli_rss["count"] == 2
                and mcp_rss["data"]["items"] == cli_rss["items"]
            ),
            "missing_fixture_local_error": replies[6]["result"]["isError"] is True and "fixture" in missing_err.get("error", "").lower(),
            "absent_tool_local_error": replies[7]["result"]["isError"] is True and "unknown tool" in absent_err.get("error", "").lower(),
            "child_venv_cfn_schema_lookup": (
                replies[8]["result"]["isError"] is False
                and mcp_cfn.get("data", {}).get("typeName") == "AWS::S3Vectors::Index"
            ),
        }

        return {
            "passed": all(checks.values()),
            "archive_sha256": packaged["archive_sha256"],
            "verified_files": extracted.get("verified_files", 0),
            "checks": checks,
            "archive_errors": extracted["errors"],
            "manifest_errors": manifest_check["errors"],
            "resolution_errors": exec_resolution["errors"],
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify local-first agent plugin manifests, external MCP policies, and staged bundles.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("verify-manifests", help="Validate default plugin, marketplace, MCP, and external policy manifests.")
    sub.add_parser("verify-bundle", help="Package, digest-verify, extract out-of-tree, and run offline stdio MCP + CLI parity checks.")

    pkg = sub.add_parser("package-bundle", help="Build a reproducible .tar.gz plugin bundle archive with per-file SHA-256 digests.")
    pkg.add_argument("--out", required=True, help="Output .tar.gz archive path.")

    ext = sub.add_parser("validate-external-profile", help="Evaluate an explicitly selected optional external MCP profile.")
    ext.add_argument("--policy", default=str(REPO_ROOT / "policies" / "mcp_external_profiles.json"))
    ext.add_argument("--select", action="append", default=[], help="Explicitly selected optional external profile name.")
    ext.add_argument("--approve-external", action="append", default=[], help="Explicitly approved optional external profile name.")
    ext.add_argument("--profile", required=True, help="Target profile name to evaluate.")
    ext.add_argument("--expected-host", required=True, help="Expected destination hostname.")

    args = parser.parse_args(argv)
    if args.cmd == "verify-manifests":
        result = verify_manifests(REPO_ROOT)
        print(json.dumps(result, indent=2))
        return 0 if result["passed"] else 1
    if args.cmd == "verify-bundle":
        result = verify_distributed_bundle(REPO_ROOT)
        print(json.dumps(result, indent=2))
        return 0 if result["passed"] else 1
    if args.cmd == "package-bundle":
        result = package_distributed_bundle(REPO_ROOT, Path(args.out))
        print(json.dumps(result, indent=2))
        return 0
    if args.cmd == "validate-external-profile":
        policy = json.loads(Path(args.policy).read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as home:
            result = evaluate_external_profile_request(
                policy,
                profile_name=args.profile,
                selected_profiles=args.select,
                approved_profiles=args.approve_external,
                expected_host=args.expected_host,
                child_env=_clean_profile_env(home),
            )
        print(json.dumps(result, indent=2))
        return 0 if result["approved"] else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
