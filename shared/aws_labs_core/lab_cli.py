"""Shared CLI entrypoints for lab plan/deploy/validate/destroy scripts."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .lifecycle import (
    build_standard_plan,
    deploy_cfn_stack,
    destroy_cfn_stack,
    ensure_run_id,
    inventory_path,
    read_inventory,
    redact_account_ids,
    template_digest,
    validate_allowed_account_id,
)


def run_plan_cli(
    lab_root: Path,
    *,
    stack_prefix: str,
    price_card: dict[str, Any],
    permissions_summary: list[str],
    short_lived_resources: list[str],
    could_incur_charges: list[str],
) -> int:
    parser = argparse.ArgumentParser(description=f"Plan {lab_root.name} lab")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--region", default="us-west-2")
    args = parser.parse_args()
    plan = build_standard_plan(
        lab_root,
        run_id=ensure_run_id(args.run_id),
        region=args.region,
        stack_prefix=stack_prefix,
        price_card=price_card,
        permissions_summary=permissions_summary,
        short_lived_resources=short_lived_resources,
        could_incur_charges=could_incur_charges,
    )
    print(json.dumps(plan, indent=2, sort_keys=True))
    return 0


def run_deploy_cli(
    lab_root: Path,
    *,
    stack_prefix: str,
    extra_param_builder: Callable[[argparse.Namespace], list[str]] | None = None,
    lambda_output_keys: tuple[str, ...] = (),
    s3_fixture_uploads: list[tuple[str, str, str]] | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=f"Deploy {lab_root.name} sandbox stack")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--sandbox-confirm", required=True)
    parser.add_argument("--allowed-account-id", default=os.environ.get("AWS_LABS_ALLOWED_ACCOUNT_ID", ""))
    parser.add_argument("--region", default="us-west-2")
    args = parser.parse_args()

    if args.sandbox_confirm != "yes-sandbox":
        print("ERROR: refusing deploy. Pass --sandbox-confirm yes-sandbox.", file=sys.stderr)
        return 2
    try:
        acct = validate_allowed_account_id(args.allowed_account_id)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    extra = extra_param_builder(args) if extra_param_builder else []
    inv_path, inv = deploy_cfn_stack(
        lab_root,
        run_id=ensure_run_id(args.run_id),
        stack_prefix=stack_prefix,
        region=args.region,
        allowed_account_id=acct,
        extra_params=extra,
        lambda_output_keys=lambda_output_keys,
        s3_fixture_uploads=s3_fixture_uploads,
    )
    print(
        json.dumps(
            {
                "deployed": True,
                "inventory": str(inv_path),
                "stack_name": inv["stack_name"],
                "lambda_zip_digests_sha256": inv.get("lambda_zip_digests_sha256", {}),
            },
            indent=2,
        )
    )
    return 0


def run_validate_cli(
    lab_root: Path,
    *,
    offline_runner: Callable[[str], list[dict[str, Any]]],
    negative_control_desc: str,
    live_runner: Callable[[str, dict[str, Any], str], list[dict[str, Any]]] | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=f"Validate {lab_root.name} lab")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--region", default="")
    parser.add_argument("--redact", action="store_true")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    run_id = ensure_run_id(args.run_id)

    if args.offline:
        mode = "offline"
        checks = offline_runner(run_id)
    else:
        if not inventory_path(lab_root, run_id).exists():
            print(
                f"ERROR: no live run inventory found for RunId '{run_id}'. "
                "Deploy first or pass --offline explicitly.",
                file=sys.stderr,
            )
            return 2
        if live_runner is None:
            print("ERROR: live_runner not configured for this lab.", file=sys.stderr)
            return 2
        mode = "live"
        inv = read_inventory(lab_root, run_id)
        eff_region = args.region or inv.get("region", "us-west-2")
        checks = live_runner(run_id, inv, eff_region)

    receipt = {
        "lab": lab_root.name,
        "run_id": run_id,
        "stage": "Validate & play",
        "mode": mode,
        "label": "SIMULATED offline preview (zero AWS spend)" if mode == "offline" else "LIVE sandbox receipt (operator-run)",
        "live_status_label": "simulated-offline" if mode == "offline" else "live-operator-run",
        "template_digest_sha256": template_digest(lab_root / "infra" / "template.yaml"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
        "summary": {
            "passed": all(c.get("pass") is True for c in checks),
            "unknown_count": sum(1 for c in checks if c.get("status") == "unknown"),
            "check_count": len(checks),
            "negative_control": negative_control_desc,
        },
    }
    text = json.dumps(receipt, indent=2, sort_keys=True)
    if args.redact:
        text = redact_account_ids(text)
    print(text)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    return 0 if receipt["summary"]["passed"] else 1


def run_destroy_cli(lab_root: Path, *, stack_prefix: str) -> int:
    parser = argparse.ArgumentParser(description=f"Destroy {lab_root.name} sandbox stack")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--region", default="us-west-2")
    parser.add_argument("--redact", action="store_true")
    args = parser.parse_args()
    receipt = destroy_cfn_stack(
        lab_root,
        run_id=ensure_run_id(args.run_id),
        stack_prefix=stack_prefix,
        region=args.region,
        redact=args.redact,
    )
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0 if receipt["clean"] else 1
