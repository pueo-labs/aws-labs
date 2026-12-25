#!/usr/bin/env python3
"""One-approval bounded lifecycle runner with unconditional teardown on error/SIGINT (#12).

Wraps plan -> deploy -> validate -> ALWAYS destroy & verify in try/finally with
SIGINT/SIGTERM signal handlers, ending in a redacted digest-bound receipt.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from common import (  # noqa: E402
    ensure_run_id,
    redact_account_ids,
    template_digest,
)
from deploy import deploy_stack, validate_allowed_account_id  # noqa: E402
from destroy import destroy_stack  # noqa: E402
from plan import build_plan  # noqa: E402
from validate import run_live, run_offline  # noqa: E402


def execute_bounded_run(
    *,
    run_id: str,
    region: str = "us-west-2",
    model_id: str = "amazon.nova-lite-v1:0",
    allowed_account_id: str = "",
    offline: bool = False,
    redact: bool = True,
    deploy_fn: Callable[..., Any] = deploy_stack,
    validate_live_fn: Callable[..., dict[str, Any]] = run_live,
    destroy_fn: Callable[..., dict[str, Any]] = destroy_stack,
) -> dict[str, Any]:
    plan = build_plan(run_id, region, model_id)
    digest = template_digest()

    if offline:
        val_receipt = run_offline(run_id)
        out = {
            "lab": "agentcore-member-services",
            "run_id": run_id,
            "mode": "offline",
            "template_digest_sha256": digest,
            "plan": plan,
            "validate": val_receipt,
            "destroy": {"skipped": True, "reason": "offline_mode", "clean": True},
            "summary": {"passed": val_receipt["summary"]["passed"], "clean": True},
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
        return json.loads(redact_account_ids(json.dumps(out))) if redact else out

    expected_account = validate_allowed_account_id(allowed_account_id)
    interrupted = {"flag": False, "signal": None}

    def _handle_signal(signum: int, _frame: Any) -> None:
        interrupted["flag"] = True
        interrupted["signal"] = signum
        raise KeyboardInterrupt(f"Received signal {signum}")

    prev_int = signal.getsignal(signal.SIGINT)
    prev_term = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    deploy_ok = False
    deploy_error = ""
    validate_receipt: dict[str, Any] | None = None
    destroy_receipt: dict[str, Any] | None = None
    destroy_error = ""

    try:
        _inv_path, session_info = deploy_fn(
            run_id=run_id,
            region=region,
            model_id=model_id,
            allowed_account_id=expected_account,
        )
        deploy_ok = True
        validate_receipt = validate_live_fn(
            run_id,
            region,
            demo_password=session_info.get("demo_password", ""),
        )
    except KeyboardInterrupt as exc:
        deploy_error = f"Interrupted: {exc}"
    except Exception as exc:  # noqa: BLE001
        deploy_error = str(exc)
    finally:
        # Unconditional teardown whenever a live run started (#12).
        try:
            destroy_receipt = destroy_fn(run_id=run_id, region=region, redact=redact)
        except Exception as exc:  # noqa: BLE001
            destroy_error = str(exc)
            destroy_receipt = {"clean": False, "error": destroy_error}
        signal.signal(signal.SIGINT, prev_int)
        signal.signal(signal.SIGTERM, prev_term)

    val_passed = bool((validate_receipt or {}).get("summary", {}).get("passed"))
    clean = bool((destroy_receipt or {}).get("clean") is True)
    receipt: dict[str, Any] = {
        "lab": "agentcore-member-services",
        "run_id": run_id,
        "mode": "live",
        "region": region,
        "model_id": model_id,
        "template_digest_sha256": digest,
        "interrupted": interrupted["flag"],
        "deploy_ok": deploy_ok,
        "deploy_error": deploy_error or None,
        "validate": validate_receipt,
        "destroy": destroy_receipt,
        "summary": {
            "passed": deploy_ok and val_passed and not interrupted["flag"],
            "clean": clean,
        },
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }
    if redact:
        receipt = json.loads(redact_account_ids(json.dumps(receipt)))
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description="Bounded single-approval lifecycle runner")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--region", default="us-west-2")
    parser.add_argument("--model-id", default="amazon.nova-lite-v1:0")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--sandbox-confirm", default="")
    parser.add_argument("--allowed-account-id", default=os.environ.get("ACMS_ALLOWED_ACCOUNT_ID", ""))
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    run_id = ensure_run_id(args.run_id)
    if not args.offline and args.sandbox_confirm != "yes-sandbox":
        print("ERROR: pass --sandbox-confirm yes-sandbox (or --offline).", file=sys.stderr)
        return 2

    receipt = execute_bounded_run(
        run_id=run_id,
        region=args.region,
        model_id=args.model_id,
        allowed_account_id=args.allowed_account_id,
        offline=args.offline,
    )
    text = json.dumps(receipt, indent=2, sort_keys=True)
    print(text)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    return 0 if (receipt["summary"]["passed"] and receipt["summary"]["clean"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
