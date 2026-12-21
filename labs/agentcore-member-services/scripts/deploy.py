#!/usr/bin/env python3
"""Deploy stage: cross-platform sandbox-only CloudFormation apply with unique RunId.

Requires explicit --sandbox-confirm yes-sandbox. Packages synthetic backend + fixtures
with zipfile and writes labs/agentcore-member-services/.runs/<RunId>.inventory.json
without secrets.
"""

from __future__ import annotations

import argparse
import json
import secrets
import string
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    LAB_ROOT,
    TEMPLATE_PATH,
    ensure_run_id,
    require_aws_cli,
    stack_name,
    template_digest,
    write_inventory,
)

BACKEND_FILES = ("handler.py", "tools.py", "fixture_loader.py", "policy.py", "__init__.py")
WEBAPP_FILES = ("web_handler.py", "index.html")
DEMO_USERNAME = "demo-teller"


def _run_aws(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(["aws", *args], capture_output=True, text=True, check=False)
    if check and proc.returncode != 0:
        raise RuntimeError(f"aws {' '.join(args[:3])} failed:\n{proc.stderr or proc.stdout}")
    return proc


def _build_lambda_zip(dest_zip: Path) -> None:
    backend_dir = LAB_ROOT / "backend"
    fixtures_dir = LAB_ROOT / "fixtures"
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in BACKEND_FILES:
            zf.write(backend_dir / fname, arcname=fname)
        for fpath in sorted(fixtures_dir.rglob("*")):
            if fpath.is_file():
                rel = fpath.relative_to(LAB_ROOT).as_posix()
                zf.write(fpath, arcname=rel)


def _build_webapp_zip(dest_zip: Path) -> None:
    webapp_dir = LAB_ROOT / "webapp"
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in WEBAPP_FILES:
            zf.write(webapp_dir / fname, arcname=fname)


def _generate_demo_password() -> str:
    # Meets Cognito policy (>=12 chars: upper, lower, digit, symbol) without shell-awkward quotes.
    chars = (
        [secrets.choice(string.ascii_uppercase) for _ in range(4)]
        + [secrets.choice(string.ascii_lowercase) for _ in range(6)]
        + [secrets.choice(string.digits) for _ in range(4)]
        + [secrets.choice("!@#%^-_=") for _ in range(2)]
    )
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def _ensure_cognito_demo_user(user_pool_id: str, username: str, password: str, region: str) -> None:
    create = _run_aws(
        [
            "cognito-idp",
            "admin-create-user",
            "--user-pool-id",
            user_pool_id,
            "--username",
            username,
            "--message-action",
            "SUPPRESS",
            "--region",
            region,
        ],
        check=False,
    )
    if create.returncode != 0 and "UsernameExistsException" not in (create.stderr + create.stdout):
        raise RuntimeError(f"cognito admin-create-user failed:\n{create.stderr or create.stdout}")
    _run_aws(
        [
            "cognito-idp",
            "admin-set-user-password",
            "--user-pool-id",
            user_pool_id,
            "--username",
            username,
            "--password",
            password,
            "--permanent",
            "--region",
            region,
        ]
    )


def _print_failure_events(sname: str, region: str) -> None:
    proc = _run_aws(
        [
            "cloudformation",
            "describe-stack-events",
            "--stack-name",
            sname,
            "--region",
            region,
            "--query",
            "StackEvents[?contains(ResourceStatus, 'FAILED')].[LogicalResourceId,ResourceType,ResourceStatus,ResourceStatusReason]",
            "--output",
            "json",
        ],
        check=False,
    )
    if proc.returncode == 0 and proc.stdout.strip():
        print("CloudFormation failure events:", file=sys.stderr)
        print(proc.stdout, file=sys.stderr)


def deploy_stack(
    run_id: str,
    region: str = "us-west-2",
    model_id: str = "amazon.nova-lite-v1:0",
    policy_mode: str = "ENFORCE",
    demo_password: str = "",
) -> tuple[Path, dict[str, Any]]:
    require_aws_cli()
    sname = stack_name(run_id)
    ident = json.loads(_run_aws(["sts", "get-caller-identity", "--output", "json"]).stdout)
    account_id = ident["Account"]
    print(f"Deploying stack {sname} in {region} (account *{account_id[-4:]})", file=sys.stderr)
    print("Live status label: ready-for-sandbox-test (not live-verified by this repo)", file=sys.stderr)

    params = [
        f"ParameterKey=RunId,ParameterValue={run_id}",
        "ParameterKey=SandboxConfirm,ParameterValue=yes-sandbox",
        f"ParameterKey=RegionPin,ParameterValue={region}",
        f"ParameterKey=ModelId,ParameterValue={model_id}",
        f"ParameterKey=PolicyEnforcementMode,ParameterValue={policy_mode}",
    ]

    with tempfile.TemporaryDirectory() as tmp:
        zip_path = Path(tmp) / "memberops-backend.zip"
        web_zip_path = Path(tmp) / "memberops-webapp.zip"
        _build_lambda_zip(zip_path)
        _build_webapp_zip(web_zip_path)

        exists = _run_aws(
            ["cloudformation", "describe-stacks", "--stack-name", sname, "--region", region],
            check=False,
        )
        common_cfn = [
            "--stack-name",
            sname,
            "--region",
            region,
            "--template-body",
            f"file://{TEMPLATE_PATH}",
            "--parameters",
            *params,
            "--capabilities",
            "CAPABILITY_NAMED_IAM",
            "--tags",
            "Key=lab,Value=agentcore-member-services",
            f"Key=run-id,Value={run_id}",
        ]

        if exists.returncode == 0:
            stack_info = json.loads(exists.stdout)["Stacks"][0]
            if stack_info.get("StackStatus") == "ROLLBACK_COMPLETE":
                print(f"Deleting prior ROLLBACK_COMPLETE stack {sname}...", file=sys.stderr)
                _run_aws(["cloudformation", "delete-stack", "--stack-name", sname, "--region", region])
                _run_aws(["cloudformation", "wait", "stack-delete-complete", "--stack-name", sname, "--region", region])
                exists = _run_aws(
                    ["cloudformation", "describe-stacks", "--stack-name", sname, "--region", region],
                    check=False,
                )

        if exists.returncode == 0:
            upd = _run_aws(["cloudformation", "update-stack", *common_cfn], check=False)
            combined = upd.stdout + upd.stderr
            if upd.returncode != 0 and "No updates are to be performed" not in combined:
                _print_failure_events(sname, region)
                raise RuntimeError(f"update-stack failed:\n{combined}")
            if upd.returncode == 0:
                wait = _run_aws(
                    ["cloudformation", "wait", "stack-update-complete", "--stack-name", sname, "--region", region],
                    check=False,
                )
                if wait.returncode != 0:
                    _print_failure_events(sname, region)
                    raise RuntimeError(wait.stderr or wait.stdout)
        else:
            _run_aws(["cloudformation", "create-stack", *common_cfn])
            wait = _run_aws(
                ["cloudformation", "wait", "stack-create-complete", "--stack-name", sname, "--region", region],
                check=False,
            )
            if wait.returncode != 0:
                _print_failure_events(sname, region)
                raise RuntimeError(wait.stderr or wait.stdout)

        stack_desc = json.loads(
            _run_aws(
                ["cloudformation", "describe-stacks", "--stack-name", sname, "--region", region, "--output", "json"]
            ).stdout
        )["Stacks"][0]
        outputs_map = {o["OutputKey"]: o["OutputValue"] for o in stack_desc.get("Outputs", [])}

        for fn_key, zpath in (("LambdaName", zip_path), ("WebLambdaName", web_zip_path)):
            fn_name = outputs_map[fn_key]
            _run_aws(
                [
                    "lambda",
                    "update-function-code",
                    "--function-name",
                    fn_name,
                    "--zip-file",
                    f"fileb://{zpath}",
                    "--region",
                    region,
                ]
            )
            _run_aws(
                ["lambda", "wait", "function-updated-v2", "--function-name", fn_name, "--region", region],
                check=False,
            )

        effective_password = demo_password or _generate_demo_password()
        _ensure_cognito_demo_user(outputs_map["UserPoolId"], DEMO_USERNAME, effective_password, region)

    resources = json.loads(
        _run_aws(
            [
                "cloudformation",
                "list-stack-resources",
                "--stack-name",
                sname,
                "--region",
                region,
                "--query",
                "StackResourceSummaries[].{LogicalId:LogicalResourceId,Type:ResourceType,PhysicalId:PhysicalResourceId,Status:ResourceStatus}",
                "--output",
                "json",
            ]
        ).stdout
    )

    inventory: dict[str, Any] = {
        "lab": "agentcore-member-services",
        "run_id": run_id,
        "stack_name": sname,
        "region": region,
        "account_id_hash_hint": account_id[-4:],
        "model_id": model_id,
        "policy_mode": policy_mode,
        "template_digest_sha256": template_digest(),
        "live_status_label": "ready-for-sandbox-test",
        "outputs": {
            "harness_arn": outputs_map.get("HarnessArn", ""),
            "harness_id": outputs_map.get("HarnessId", ""),
            "gateway_arn": outputs_map.get("GatewayArn", ""),
            "gateway_id": outputs_map.get("GatewayId", ""),
            "gateway_url": outputs_map.get("GatewayUrl", ""),
            "policy_engine_arn": outputs_map.get("PolicyEngineArn", ""),
            "policy_engine_id": outputs_map.get("PolicyEngineId", ""),
            "lambda_arn": outputs_map.get("LambdaArn", ""),
            "lambda_name": outputs_map.get("LambdaName", ""),
            "log_group_name": outputs_map.get("LogGroupName", f"/aws/lambda/acms-tools-{run_id}"),
            "caller_role_arn": outputs_map.get("CallerRoleArn", ""),
            "web_app_url": outputs_map.get("WebAppUrl", ""),
            "web_api_id": outputs_map.get("WebApiId", ""),
            "web_lambda_name": outputs_map.get("WebLambdaName", ""),
            "web_log_group_name": outputs_map.get("WebLogGroupName", f"/aws/lambda/acms-webapp-{run_id}"),
            "user_pool_id": outputs_map.get("UserPoolId", ""),
            "user_pool_client_id": outputs_map.get("UserPoolClientId", ""),
            "ledger_table_name": outputs_map.get("LedgerTableName", f"acms-ledger-{run_id}"),
            "demo_username": DEMO_USERNAME,
        },
        "stack_resources": resources,
    }
    inv_path = write_inventory(run_id, inventory)
    print(f"Wrote inventory {inv_path} (no secrets)", file=sys.stderr)
    return inv_path, {
        "web_app_url": outputs_map.get("WebAppUrl", ""),
        "demo_username": DEMO_USERNAME,
        "demo_password": effective_password,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy Member Operations AgentCore sandbox")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--sandbox-confirm", required=True)
    parser.add_argument("--region", default="us-west-2")
    parser.add_argument("--model-id", default="amazon.nova-lite-v1:0")
    parser.add_argument("--policy-mode", default="ENFORCE", choices=("ENFORCE", "LOG_ONLY"))
    parser.add_argument("--demo-password", default="", help="Optional Cognito demo-teller password")
    args = parser.parse_args()

    if args.sandbox_confirm != "yes-sandbox":
        print(
            "ERROR: refusing deploy. Pass --sandbox-confirm yes-sandbox for an allowlisted sandbox account.",
            file=sys.stderr,
        )
        return 2

    run_id = ensure_run_id(args.run_id)
    inv_path, session_info = deploy_stack(
        run_id=run_id,
        region=args.region,
        model_id=args.model_id,
        policy_mode=args.policy_mode,
        demo_password=args.demo_password,
    )
    print(
        json.dumps(
            {
                "deployed": True,
                "run_id": run_id,
                "inventory": str(inv_path),
                "web_app_url": session_info["web_app_url"],
                "demo_username": session_info["demo_username"],
                "demo_password": session_info["demo_password"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
