"""Reusable lifecycle primitives obeying docs/LIFECYCLE.md across all labs."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

RUN_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{2,23}$")
_ACCOUNT_ID_RE = re.compile(r"^[0-9]{12}$")
_IAM_PRINCIPAL_RE = re.compile(r"^arn:aws:iam::([0-9]{12}):(user|role)/([A-Za-z0-9+=,.@/_-]+)$")
_STS_ASSUMED_ROLE_RE = re.compile(r"^arn:aws:sts::([0-9]{12}):assumed-role/([^/]+)/[^/]+$")
_ARN_ACCOUNT_RE = re.compile(r"(arn:aws[^:]*:[^:]*:[^:]*:)\d{12}(:)")
_JSON_ACCOUNT_RE = re.compile(r'("(?:account_id|accountId|Account|allowed_account_id)"\s*:\s*")\d{12}(")')
_COLON_ACCOUNT_RE = re.compile(r":\d{12}:")
ALLOWED_EXAMPLE_ACCOUNTS = {"123456789012", "111122223333", "000000000000", "999999999999"}

_FRUGAL_LABELS = {
    "nat_gateway": "NAT Gateway",
    "hosted_ui": "Hosted UI",
    "durable_database": "Durable database",
    "managed_memory": "Managed Memory",
    "continuous_evaluations": "Continuous Evaluations",
    "provisioned_capacity": "Provisioned capacity",
    "paid_fallback": "Paid model fallback",
    "vpc_endpoints": "VPC Endpoints",
    "always_on_cluster": "Always-on cluster",
}

_NOT_FOUND_CODES = (
    "ValidationError",
    "ResourceNotFoundException",
    "NoSuchEntity",
    "NotFoundException",
    "NoSuchBucket",
    "EntityNotFoundException",
)


def ensure_run_id(run_id: str) -> str:
    if not RUN_ID_RE.match(run_id):
        raise SystemExit(
            f"Invalid RunId '{run_id}'. Use 3-24 alphanumeric chars starting with a letter."
        )
    return run_id


def validate_allowed_account_id(account_id: str) -> str:
    cleaned = account_id.strip()
    if not _ACCOUNT_ID_RE.match(cleaned):
        raise ValueError(
            "Invalid or missing --allowed-account-id (or AWS_LABS_ALLOWED_ACCOUNT_ID); "
            "pass a 12-digit AWS account ID."
        )
    return cleaned


def normalize_caller_principal_arn(sts_arn: str) -> str:
    cleaned = sts_arn.strip()
    if _IAM_PRINCIPAL_RE.match(cleaned):
        return cleaned
    sts_match = _STS_ASSUMED_ROLE_RE.match(cleaned)
    if sts_match:
        account_id, role_name = sts_match.groups()
        return f"arn:aws:iam::{account_id}:role/{role_name}"
    raise ValueError(
        f"Unsupported or overbroad caller ARN '{sts_arn}'; use an IAM user, IAM role, "
        "or STS assumed-role ARN (not account root)."
    )


def redact_account_ids(text: str) -> str:
    redacted = _ARN_ACCOUNT_RE.sub(r"\1<account-id>\2", text)
    redacted = _JSON_ACCOUNT_RE.sub(r"\1<account-id>\2", redacted)
    redacted = _COLON_ACCOUNT_RE.sub(":<account-id>:", redacted)
    redacted = re.sub(r"(?i)(account(?:\s+id)?[:=\s]+)\d{12}\b", r"\1<account-id>", redacted)
    return redacted


def template_digest(template_path: Path) -> str:
    return hashlib.sha256(template_path.read_bytes()).hexdigest()


def load_manifest(lab_root: Path) -> dict[str, Any]:
    return json.loads((lab_root / "manifest.json").read_text(encoding="utf-8"))


def excluded_from_frugal_defaults(frugal_defaults: dict[str, Any]) -> list[str]:
    """Derive excluded_by_default solely from manifest frugal_defaults so they never disagree."""
    excluded: list[str] = []
    for key, val in frugal_defaults.items():
        if val is False:
            excluded.append(_FRUGAL_LABELS.get(key, key.replace("_", " ").title()))
    return excluded


def inventory_path(lab_root: Path, run_id: str) -> Path:
    runs_dir = lab_root / ".runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    return runs_dir / f"{run_id}.inventory.json"


def write_inventory(lab_root: Path, run_id: str, payload: dict[str, Any]) -> Path:
    path = inventory_path(lab_root, run_id)
    safe = dict(payload)
    for key in list(safe.keys()):
        if any(tok in key.lower() for tok in ("secret", "password", "token", "credential", "key")):
            if key.lower() not in {"model_id", "modelid", "run_id", "runid", "key_schema"}:
                safe.pop(key, None)
    safe["written_at"] = datetime.now(timezone.utc).isoformat()
    safe["contains_secrets"] = False
    path.write_text(json.dumps(safe, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def read_inventory_optional(lab_root: Path, run_id: str) -> dict[str, Any] | None:
    path = inventory_path(lab_root, run_id)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def read_inventory(lab_root: Path, run_id: str) -> dict[str, Any]:
    inv = read_inventory_optional(lab_root, run_id)
    if inv is None:
        raise SystemExit(f"No local run inventory at {inventory_path(lab_root, run_id)}. Deploy first.")
    return inv


def classify_teardown(
    observations: list[dict[str, Any]],
    expected_keys: set[str] | list[str],
) -> dict[str, Any]:
    """Pure 3-valued teardown classifier: absent | present | unknown.

    Any present, unknown, or missing expected check makes clean == False.
    """
    expected = set(expected_keys)
    observed_keys: set[str] = set()
    absent: list[dict[str, Any]] = []
    present: list[dict[str, Any]] = []
    unknown: list[dict[str, Any]] = []

    for obs in observations:
        key = obs.get("key") or f"{obs.get('type')}:{obs.get('resource')}"
        observed_keys.add(key)
        status = obs.get("status", "unknown")
        if status == "absent":
            absent.append(obs)
        elif status == "present":
            present.append(obs)
        else:
            unknown.append(obs)

    missing_expected = sorted(expected - observed_keys)
    for mk in missing_expected:
        unknown.append(
            {
                "key": mk,
                "type": mk.split(":", 1)[0],
                "resource": mk.split(":", 1)[1] if ":" in mk else mk,
                "status": "unknown",
                "error": "Expected check missing from teardown observations",
            }
        )

    clean = (len(present) == 0) and (len(unknown) == 0) and (len(missing_expected) == 0) and (len(observations) > 0)
    return {
        "absent": absent,
        "present": present,
        "unknown": unknown,
        "missing_expected": missing_expected,
        "expected_count": len(expected),
        "observed_count": len(observations),
        "clean": clean,
    }


def classify_live(outcome: str, detail: dict[str, Any] | None = None) -> dict[str, Any]:
    """Three-valued live check outcome: pass | fail | unknown (unknown is never pass)."""
    if outcome not in ("pass", "fail", "unknown"):
        outcome = "unknown"
    return {
        "status": outcome,
        "pass": outcome == "pass",
        "detail": detail or {},
    }


def run_cfn_lint(
    template_path: Path,
    *,
    region: str = "us-west-2",
    parameters: list[str] | None = None,
    fail_on_w1031: bool = True,
) -> tuple[bool, list[str]]:
    """Run venv cfn-lint via cfnlint.runner.main with zero E3001/E3006 exemptions."""
    cmd = [
        sys.executable,
        "-c",
        "import sys; from cfnlint.runner import main; sys.exit(main())",
        str(template_path),
        "--regions",
        region,
    ]
    if parameters:
        cmd.extend(["--parameters", *parameters])
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    if "ModuleNotFoundError" in combined and "cfnlint" in combined:
        return False, ["cfnlint not installed in current Python environment"]
    pattern = r"\b(E\d{4}|W1031)\b" if fail_on_w1031 else r"\b(E\d{4})\b"
    errors = [line for line in combined.splitlines() if re.search(pattern, line)]
    return (len(errors) == 0 and proc.returncode in (0, 4, 8)), errors


def build_standard_plan(
    lab_root: Path,
    *,
    run_id: str,
    region: str,
    stack_prefix: str,
    price_card: dict[str, Any],
    permissions_summary: list[str],
    short_lived_resources: list[str],
    could_incur_charges: list[str],
) -> dict[str, Any]:
    manifest = load_manifest(lab_root)
    tpl_path = lab_root / "infra" / "template.yaml"
    sname = f"{stack_prefix}-{run_id.lower()}"
    frugal = manifest.get("frugal_defaults", {})
    pc = dict(price_card)
    pc["excluded_by_default"] = excluded_from_frugal_defaults(frugal)
    return {
        "stage": "Plan",
        "lab": manifest["slug"],
        "title": manifest["title"],
        "industry": manifest.get("industry", ""),
        "aws_services": manifest.get("aws_services", []),
        "account_class": "sandbox-only (operator must confirm allowlisted sandbox account)",
        "region": region,
        "run_id": run_id,
        "stack_name": sname,
        "template": str(tpl_path.relative_to(lab_root.parent.parent)),
        "template_digest_sha256": template_digest(tpl_path),
        "manifest_version": manifest.get("version"),
        "evidence_tier": manifest.get("evidence_tier", "offline_validated"),
        "permissions_summary": permissions_summary,
        "short_lived_resources": short_lived_resources,
        "optional_excluded": frugal,
        "could_incur_charges": could_incur_charges,
        "price_card": pc,
        "next_step": (
            f"Review this plan, then run python scripts/deploy.py --run-id {run_id} "
            f"--sandbox-confirm yes-sandbox --allowed-account-id <12-digit-account-id> --region {region}"
        ),
    }


def _default_run_aws(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["aws", *args], capture_output=True, text=True, check=False)


def _is_not_found_proc(proc: subprocess.CompletedProcess[str]) -> bool:
    if proc.returncode == 0:
        return False
    combined = proc.stderr + proc.stdout
    if any(code in combined for code in _NOT_FOUND_CODES):
        return True
    lower = combined.lower()
    return "does not exist" in lower or "cannot be found" in lower


def package_lambda_zip(
    lab_root: Path,
    dest_zip: Path,
    *,
    include_dirs: tuple[str, ...] = ("src", "fixtures"),
) -> str:
    """Build a deterministic Lambda deployment zip bundling src/ and fixtures/; return SHA-256."""
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_dir in include_dirs:
            folder = lab_root / rel_dir
            if not folder.exists():
                continue
            for file_path in sorted(folder.rglob("*")):
                if not file_path.is_file() or "__pycache__" in file_path.parts or file_path.suffix == ".pyc":
                    continue
                if rel_dir == "src":
                    # Place src/*.py at zip root so Handler: module.lambda_handler resolves directly in Lambda,
                    # AND under src/ so package imports work identically.
                    arc_root = file_path.relative_to(folder).as_posix()
                    zf.write(file_path, arcname=arc_root)
                arc_rel = file_path.relative_to(lab_root).as_posix()
                zf.write(file_path, arcname=arc_rel)
    return hashlib.sha256(dest_zip.read_bytes()).hexdigest()


def deploy_cfn_stack(
    lab_root: Path,
    *,
    run_id: str,
    stack_prefix: str,
    region: str,
    allowed_account_id: str,
    extra_params: list[str] | None = None,
    lambda_output_keys: tuple[str, ...] = (),
    s3_fixture_uploads: list[tuple[str, str, str]] | None = None,
    aws_runner: Callable[[list[str]], subprocess.CompletedProcess[str]] = _default_run_aws,
    require_cli: bool = True,
) -> tuple[Path, dict[str, Any]]:
    """Sandbox-guarded CloudFormation deploy with early inventory write, real Lambda zip upload, and S3 seeding."""
    expected_account = validate_allowed_account_id(allowed_account_id)
    if require_cli and shutil.which("aws") is None:
        raise SystemExit("aws CLI not found. Install AWS CLI v2 before live sandbox steps.")

    manifest = load_manifest(lab_root)
    tpl_path = lab_root / "infra" / "template.yaml"
    sname = f"{stack_prefix}-{run_id.lower()}"

    ident_proc = aws_runner(["sts", "get-caller-identity", "--output", "json"])
    if ident_proc.returncode != 0:
        raise RuntimeError(f"sts get-caller-identity failed: {ident_proc.stderr or ident_proc.stdout}")
    ident = json.loads(ident_proc.stdout)
    account_id = ident["Account"]
    if account_id != expected_account:
        raise RuntimeError(
            f"Refusing deploy: active AWS account *{account_id[-4:]} does not match "
            f"--allowed-account-id *{expected_account[-4:]}."
        )

    tpl_text = tpl_path.read_text(encoding="utf-8")
    extra_list = list(extra_params or [])
    extra_keys = {p.split(",")[0].replace("ParameterKey=", "") for p in extra_list if "ParameterKey=" in p}
    params = [
        f"ParameterKey=RunId,ParameterValue={run_id}",
        "ParameterKey=SandboxConfirm,ParameterValue=yes-sandbox",
    ]
    if re.search(r"^\s+RegionPin:\s*$", tpl_text, re.MULTILINE) and "RegionPin" not in extra_keys:
        params.append(f"ParameterKey=RegionPin,ParameterValue={region}")
    if re.search(r"^\s+BucketSuffix:\s*$", tpl_text, re.MULTILINE) and "BucketSuffix" not in extra_keys:
        params.append(f"ParameterKey=BucketSuffix,ParameterValue={run_id.lower()}")
    params.extend(extra_list)
    common_cfn = [
        "--stack-name",
        sname,
        "--region",
        region,
        "--template-body",
        f"file://{tpl_path}",
        "--parameters",
        *params,
        "--capabilities",
        "CAPABILITY_NAMED_IAM",
        "--tags",
        "Key=Project,Value=aws-labs",
        "Key=Environment,Value=sandbox",
        f"Key=lab,Value={manifest['slug']}",
        f"Key=run-id,Value={run_id}",
    ]

    exists = aws_runner(["cloudformation", "describe-stacks", "--stack-name", sname, "--region", region])
    if exists.returncode == 0:
        stack_info = json.loads(exists.stdout)["Stacks"][0]
        if stack_info.get("StackStatus") in ("ROLLBACK_COMPLETE", "ROLLBACK_FAILED"):
            aws_runner(["cloudformation", "delete-stack", "--stack-name", sname, "--region", region])
            aws_runner(["cloudformation", "wait", "stack-delete-complete", "--stack-name", sname, "--region", region])
            exists = aws_runner(["cloudformation", "describe-stacks", "--stack-name", sname, "--region", region])

    stack_id = ""
    needs_wait = True
    if exists.returncode == 0:
        upd = aws_runner(["cloudformation", "update-stack", *common_cfn])
        combined = upd.stdout + upd.stderr
        if upd.returncode != 0 and "No updates are to be performed" not in combined:
            raise RuntimeError(f"update-stack failed: {combined}")
        if upd.returncode == 0:
            stack_id = json.loads(upd.stdout).get("StackId", "") if upd.stdout.strip().startswith("{") else ""
        else:
            needs_wait = False
            stack_id = stack_info.get("StackId", "")
    else:
        create = aws_runner(["cloudformation", "create-stack", *common_cfn])
        if create.returncode != 0:
            raise RuntimeError(f"create-stack failed: {create.stderr or create.stdout}")
        stack_id = json.loads(create.stdout).get("StackId", "") if create.stdout.strip().startswith("{") else ""

    # Write minimal inventory IMMEDIATELY after create/update call so destroy works on failed/interrupted deploys.
    minimal_inv: dict[str, Any] = {
        "lab": manifest["slug"],
        "run_id": run_id,
        "stack_name": sname,
        "stack_id": stack_id,
        "region": region,
        "account_id_hash_hint": account_id[-4:],
        "template_digest_sha256": template_digest(tpl_path),
        "status": "CREATING" if needs_wait else "UPDATE_COMPLETE",
        "outputs": {},
        "stack_resources": [],
    }
    inv_path = write_inventory(lab_root, run_id, minimal_inv)

    if needs_wait:
        wait_cmd = "stack-update-complete" if exists.returncode == 0 else "stack-create-complete"
        wait = aws_runner(["cloudformation", "wait", wait_cmd, "--stack-name", sname, "--region", region])
        if wait.returncode != 0:
            minimal_inv["status"] = "DEPLOY_FAILED"
            write_inventory(lab_root, run_id, minimal_inv)
            raise RuntimeError(f"{wait_cmd} failed: {wait.stderr or wait.stdout}")

    desc = aws_runner(
        ["cloudformation", "describe-stacks", "--stack-name", sname, "--region", region, "--output", "json"]
    )
    stack_obj = json.loads(desc.stdout)["Stacks"][0]
    outputs_map = {o["OutputKey"]: o["OutputValue"] for o in stack_obj.get("Outputs", [])}

    # Package and overlay real src/ + fixtures/ Lambda zip bundles whenever configured
    zip_digests: dict[str, str] = {}
    if lambda_output_keys:
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / f"{manifest['slug']}-bundle.zip"
            zhash = package_lambda_zip(lab_root, zip_path)
            for out_key in lambda_output_keys:
                fn_name = outputs_map.get(out_key)
                if not fn_name:
                    continue
                upd_fn = aws_runner(
                    [
                        "lambda",
                        "update-function-code",
                        "--function-name",
                        fn_name,
                        "--zip-file",
                        f"fileb://{zip_path}",
                        "--region",
                        region,
                    ]
                )
                if upd_fn.returncode != 0:
                    raise RuntimeError(f"update-function-code failed for {fn_name}: {upd_fn.stderr or upd_fn.stdout}")
                aws_runner(["lambda", "wait", "function-updated-v2", "--function-name", fn_name, "--region", region])
                zip_digests[fn_name] = zhash

    # Upload synthetic fixtures to S3 buckets if requested by the lab
    for bucket_out_key, local_rel, s3_key in (s3_fixture_uploads or []):
        bucket_name = outputs_map.get(bucket_out_key)
        local_file = lab_root / local_rel
        if bucket_name and local_file.exists():
            cp = aws_runner(
                ["s3", "cp", str(local_file), f"s3://{bucket_name}/{s3_key}", "--region", region]
            )
            if cp.returncode != 0:
                raise RuntimeError(f"s3 cp failed for {local_rel}: {cp.stderr or cp.stdout}")

    res_proc = aws_runner(
        [
            "cloudformation",
            "list-stack-resources",
            "--stack-name",
            sname,
            "--region",
            region,
            "--output",
            "json",
        ]
    )
    resources = json.loads(res_proc.stdout).get("StackResourceSummaries", []) if res_proc.returncode == 0 else []

    full_inv = {
        **minimal_inv,
        "stack_id": stack_obj.get("StackId", stack_id),
        "status": stack_obj.get("StackStatus", "CREATE_COMPLETE"),
        "outputs": outputs_map,
        "lambda_zip_digests_sha256": zip_digests,
        "stack_resources": [
            {
                "LogicalId": r.get("LogicalResourceId"),
                "Type": r.get("ResourceType"),
                "PhysicalId": r.get("PhysicalResourceId"),
                "Status": r.get("ResourceStatus"),
            }
            for r in resources
        ],
    }
    inv_path = write_inventory(lab_root, run_id, full_inv)
    return inv_path, full_inv


def destroy_cfn_stack(
    lab_root: Path,
    *,
    run_id: str,
    stack_prefix: str,
    region: str = "us-west-2",
    redact: bool = False,
    aws_runner: Callable[[list[str]], subprocess.CompletedProcess[str]] = _default_run_aws,
    require_cli: bool = True,
) -> dict[str, Any]:
    """Delete stack even if local inventory is missing; unknown is never clean."""
    if require_cli and shutil.which("aws") is None:
        raise SystemExit("aws CLI not found. Install AWS CLI v2 before live sandbox steps.")

    inv = read_inventory_optional(lab_root, run_id)
    sname = inv["stack_name"] if inv else f"{stack_prefix}-{run_id.lower()}"
    eff_region = (inv.get("region") if inv else None) or region
    stack_id = inv.get("stack_id", "") if inv else ""

    desc = aws_runner(["cloudformation", "describe-stacks", "--stack-name", sname, "--region", eff_region, "--output", "json"])
    if desc.returncode != 0 and inv is None:
        raise SystemExit(
            f"No local run inventory and no CloudFormation stack '{sname}' found in {eff_region}."
        )

    if desc.returncode == 0:
        stacks = json.loads(desc.stdout).get("Stacks", [])
        if stacks:
            stack_id = stacks[0].get("StackId", stack_id)
            status = stacks[0].get("StackStatus", "")
            if status != "DELETE_COMPLETE":
                # Empty any S3 buckets belonging to the stack so delete-stack never fails with BucketNotEmpty
                s3_buckets: set[str] = set()
                if inv:
                    for r in inv.get("stack_resources", []):
                        if r.get("Type") == "AWS::S3::Bucket" and r.get("PhysicalId"):
                            s3_buckets.add(str(r["PhysicalId"]))
                for bucket in sorted(s3_buckets):
                    aws_runner(["s3", "rm", f"s3://{bucket}", "--recursive", "--region", eff_region])

                del_proc = aws_runner(["cloudformation", "delete-stack", "--stack-name", sname, "--region", eff_region])
                if del_proc.returncode != 0:
                    raise RuntimeError(f"delete-stack failed: {del_proc.stderr or del_proc.stdout}")
                wait = aws_runner(
                    ["cloudformation", "wait", "stack-delete-complete", "--stack-name", sname, "--region", eff_region]
                )
                if wait.returncode != 0:
                    raise RuntimeError(f"stack-delete-complete failed: {wait.stderr or wait.stdout}")

    observations: list[dict[str, Any]] = []
    expected_keys = {f"AWS::CloudFormation::Stack:{sname}"}

    # Check 1: Stack absent
    post_desc = aws_runner(["cloudformation", "describe-stacks", "--stack-name", sname, "--region", eff_region])
    if post_desc.returncode == 0:
        st_status = "present"
        err = ""
    elif _is_not_found_proc(post_desc):
        st_status = "absent"
        err = ""
    else:
        st_status = "unknown"
        err = (post_desc.stderr or post_desc.stdout).strip()
    observations.append(
        {
            "key": f"AWS::CloudFormation::Stack:{sname}",
            "type": "AWS::CloudFormation::Stack",
            "resource": sname,
            "status": st_status,
            **({"error": err} if err else {}),
        }
    )

    # Check 2: Inspect deleted stack resources via stack ID for DELETE_SKIPPED / retained resources
    if stack_id:
        expected_keys.add(f"AWS::CloudFormation::StackResources:{stack_id}")
        lr = aws_runner(
            ["cloudformation", "list-stack-resources", "--stack-name", stack_id, "--region", eff_region, "--output", "json"]
        )
        if lr.returncode != 0:
            observations.append(
                {
                    "key": f"AWS::CloudFormation::StackResources:{stack_id}",
                    "type": "AWS::CloudFormation::StackResources",
                    "resource": stack_id,
                    "status": "unknown",
                    "error": (lr.stderr or lr.stdout).strip(),
                }
            )
        else:
            rows = json.loads(lr.stdout).get("StackResourceSummaries", [])
            retained = [
                r
                for r in rows
                if r.get("ResourceStatus") in ("DELETE_SKIPPED", "DELETE_FAILED", "CREATE_COMPLETE")
            ]
            observations.append(
                {
                    "key": f"AWS::CloudFormation::StackResources:{stack_id}",
                    "type": "AWS::CloudFormation::StackResources",
                    "resource": stack_id,
                    "status": "present" if retained else "absent",
                    "retained_count": len(retained),
                }
            )

    summary = classify_teardown(observations, expected_keys)
    receipt = {
        "stage": "Destroy & verify",
        "run_id": run_id,
        "stack_name": sname,
        "stack_id": stack_id,
        "region": eff_region,
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "observations": observations,
        "present": summary["present"],
        "unknown": summary["unknown"],
        "missing_expected": summary["missing_expected"],
        "clean": summary["clean"],
    }
    if redact:
        receipt = json.loads(redact_account_ids(json.dumps(receipt)))
    return receipt
