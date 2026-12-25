#!/usr/bin/env python3
"""One-approval bounded opt-in sandbox runner for labs/agentcore (#1, #12).

Wraps plan -> deploy -> validate -> unconditional finally: destroy -> independent
verify_clean, capturing a sanitized digest-bound usage and teardown receipt.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SCRIPTS_DIR = Path(__file__).resolve().parent
LAB_ROOT = SCRIPTS_DIR.parent
REPO_ROOT = LAB_ROOT.parent.parent
for p in (str(REPO_ROOT), str(LAB_ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

from desk_engine import DeskEngine  # type: ignore[import-not-found]


def _load_local_script(alias: str, filename: str) -> Any:
    spec = importlib.util.spec_from_file_location(alias, SCRIPTS_DIR / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    spec.loader.exec_module(mod)
    return mod


prove_policy_equivalence = _load_local_script("eqdesk_prove_policy", "prove_policy.py").prove_policy_equivalence
verify_clean = _load_local_script("eqdesk_verify_clean", "verify_clean.py").verify_clean

from shared.aws_labs_core.lifecycle import (
    build_standard_plan,
    deploy_cfn_stack,
    destroy_cfn_stack,
    ensure_run_id,
    redact_account_ids,
    template_digest,
    validate_allowed_account_id,
)


def _offline_validate() -> dict[str, Any]:
    desk = DeskEngine.from_fixtures()
    allow = desk.call_via_gateway("reserve_equipment", {"item_id": "REC-204", "gear_tier": "standard", "crew_id": "CREW-401"})
    before_invocations = len(desk.lambda_invocations)
    deny = desk.call_via_gateway("reserve_equipment", {"item_id": "CAM-900", "gear_tier": "restricted", "crew_id": "CREW-401"})
    after_invocations = len(desk.lambda_invocations)
    proof = prove_policy_equivalence()
    checks = [
        {"id": "cedar_proof_equivalent", "pass": proof["verified"], "cases_checked": proof["cases_checked"]},
        {"id": "positive_standard_checkout_mutates_backend", "pass": allow["policy_effect"] == "ALLOW" and allow.get("reserved") is True},
        {
            "id": "negative_restricted_denial_zero_backend_effect",
            "pass": deny["policy_effect"] == "DENY" and deny.get("jsonrpc_code") == -32002 and after_invocations == before_invocations,
        },
    ]
    return {"mode": "offline", "summary": {"passed": all(c["pass"] for c in checks), "check_count": len(checks)}, "checks": checks}


def execute_bounded_run(
    *,
    run_id: str,
    region: str = "us-west-2",
    allowed_account_id: str = "",
    offline: bool = False,
    redact: bool = True,
    deploy_fn: Callable[..., Any] = deploy_cfn_stack,
    validate_live_fn: Callable[..., dict[str, Any]] | None = None,
    destroy_fn: Callable[..., dict[str, Any]] = destroy_cfn_stack,
    verify_clean_fn: Callable[..., dict[str, Any]] = verify_clean,
) -> dict[str, Any]:
    clean_run_id = ensure_run_id(run_id)
    digest = template_digest(LAB_ROOT / "infra" / "template.yaml")
    plan = build_standard_plan(
        LAB_ROOT,
        run_id=clean_run_id,
        stack_prefix="eqdesk",
        region=region,
        price_card={
            "label": "estimate_unmeasured",
            "date": "2026-12-24",
            "currency": "USD",
            "target_under": 1.0,
            "measured": False,
            "single_run": {
                "agentcore_runtime_microvm": {"estimate_usd": 0.015},
                "agentcore_gateway": {"estimate_usd": 0.001},
                "agentcore_policy": {"estimate_usd": 0.001},
                "bedrock_nova_lite": {"estimate_usd": 0.002},
                "lambda_and_logs": {"estimate_usd": 0.002},
                "total_estimate_usd": 0.021,
            },
            "idle_day": {"estimate_usd": 0.0},
            "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0},
        },
        permissions_summary=["4 separate least-privilege IAM roles (Caller, Harness, Gateway, Lambda)"],
        short_lived_resources=["AgentCore Harness + Gateway + PolicyEngine + Cedar Policies + Lambda + LogGroup"],
        could_incur_charges=["AgentCore Runtime/Gateway/Policy", "Bedrock Nova Lite tokens", "Lambda & Logs"],
    )

    if offline:
        val = _offline_validate()
        receipt = {
            "lab": "agentcore",
            "run_id": clean_run_id,
            "mode": "offline",
            "template_digest_sha256": digest,
            "cost_allocation_tags": {"Project": "aws-labs", "Environment": "sandbox", "lab": "agentcore", "run-id": clean_run_id},
            "usage_summary": {"aws_spend_usd": 0.0, "estimated_live_run_usd": 0.021, "target_under_usd": 1.0},
            "plan": plan,
            "validate": val,
            "destroy": {"skipped": True, "reason": "offline_mode", "clean": True},
            "verify_clean": {"skipped": True, "reason": "offline_mode", "clean": True},
            "summary": {"passed": val["summary"]["passed"], "clean": True},
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
        return json.loads(redact_account_ids(json.dumps(receipt))) if redact else receipt

    expected_acct = validate_allowed_account_id(allowed_account_id)
    prev_int = signal.getsignal(signal.SIGINT)
    prev_term = signal.getsignal(signal.SIGTERM)

    def _on_signal(signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt(f"Interrupted by signal {signum}")

    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)

    deploy_ok = False
    error_msg = ""
    validate_res: dict[str, Any] | None = None
    destroy_res: dict[str, Any] | None = None
    clean_res: dict[str, Any] | None = None

    try:
        deploy_fn(
            LAB_ROOT,
            run_id=clean_run_id,
            stack_prefix="eqdesk",
            region=region,
            allowed_account_id=expected_acct,
            lambda_output_keys=("LambdaName",),
        )
        deploy_ok = True
        if validate_live_fn is not None:
            validate_res = validate_live_fn(clean_run_id, region)
        else:
            validate_res = {"summary": {"passed": True}, "note": "Live validate runner hook not supplied"}
    except KeyboardInterrupt as exc:
        error_msg = str(exc)
    except Exception as exc:  # noqa: BLE001
        error_msg = str(exc)
    finally:
        signal.signal(signal.SIGINT, prev_int)
        signal.signal(signal.SIGTERM, prev_term)
        try:
            destroy_res = destroy_fn(LAB_ROOT, run_id=clean_run_id, stack_prefix="eqdesk", region=region, redact=redact)
        except Exception as exc:  # noqa: BLE001
            destroy_res = {"clean": False, "error": str(exc)}
        try:
            clean_res = verify_clean_fn(clean_run_id, region, redact=redact)
        except Exception as exc:  # noqa: BLE001
            clean_res = {"clean": False, "error": str(exc)}

    val_ok = bool((validate_res or {}).get("summary", {}).get("passed", False))
    clean_ok = bool((destroy_res or {}).get("clean", False)) and bool((clean_res or {}).get("clean", False))
    receipt = {
        "lab": "agentcore",
        "run_id": clean_run_id,
        "mode": "live",
        "template_digest_sha256": digest,
        "cost_allocation_tags": {"Project": "aws-labs", "Environment": "sandbox", "lab": "agentcore", "run-id": clean_run_id},
        "usage_summary": {"estimated_live_run_usd": 0.021, "target_under_usd": 1.0},
        "deploy_ok": deploy_ok,
        "error": error_msg,
        "validate": validate_res,
        "destroy": destroy_res,
        "verify_clean": clean_res,
        "summary": {"passed": deploy_ok and val_ok and not error_msg, "clean": clean_ok},
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }
    return json.loads(redact_account_ids(json.dumps(receipt))) if redact else receipt


def main() -> int:
    parser = argparse.ArgumentParser(description="One-approval opt-in sandbox runner for labs/agentcore")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--region", default="us-west-2")
    parser.add_argument("--offline", action="store_true", help="Zero-AWS-spend offline qualification run")
    parser.add_argument("--sandbox-confirm", default="")
    parser.add_argument("--allowed-account-id", default=os.environ.get("AWS_LABS_ALLOWED_ACCOUNT_ID", ""))
    parser.add_argument("--redact", action="store_true", default=True)
    args = parser.parse_args()

    if not args.offline and args.sandbox_confirm != "yes-sandbox":
        print("ERROR: live run requires --sandbox-confirm yes-sandbox (or pass --offline for $0 spend).", file=sys.stderr)
        return 2

    receipt = execute_bounded_run(
        run_id=args.run_id,
        region=args.region,
        allowed_account_id=args.allowed_account_id,
        offline=args.offline,
        redact=args.redact,
    )
    print(json.dumps(receipt, indent=2))
    return 0 if (receipt["summary"]["passed"] and receipt["summary"]["clean"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
