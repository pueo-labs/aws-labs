#!/usr/bin/env python3
"""Validate stage for AgentCore Equipment Checkout Desk (strict --offline separation)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = LAB_ROOT.parent.parent
for p in (str(LAB_ROOT), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.desk_engine import DeskEngine  # noqa: E402

from shared.aws_labs_core.lifecycle import ensure_run_id, inventory_path, template_digest  # noqa: E402


def run_offline(run_id: str) -> dict:
    engine = DeskEngine.from_fixtures()
    lookup = engine.call_via_gateway("lookup_equipment_inventory", {"item_id": "REC-204"})
    allow_res = engine.call_via_gateway(
        "reserve_equipment", {"item_id": "REC-204", "gear_tier": "standard", "crew_id": "CREW-401"}
    )
    invocations_before_deny = len(engine.lambda_invocations)
    deny_res = engine.call_via_gateway(
        "reserve_equipment", {"item_id": "CAM-900", "gear_tier": "restricted", "crew_id": "CREW-401"}
    )
    invocations_after_deny = len(engine.lambda_invocations)

    checks = [
        {"id": "lookup_standard_recorder", "pass": lookup.get("found") is True and lookup.get("available") == 3},
        {"id": "reserve_standard_allowed", "pass": allow_res.get("reserved") is True and len(engine.reservations) == 1},
        {
            "id": "reserve_restricted_denied_before_lambda",
            "pass": (
                deny_res.get("policy_effect") == "DENY"
                and deny_res.get("jsonrpc_code") == -32002
                and deny_res.get("backend_invoked") is False
                and invocations_after_deny == invocations_before_deny
            ),
        },
    ]
    return {
        "lab": "agentcore",
        "run_id": run_id,
        "mode": "offline",
        "label": "SIMULATED offline preview (zero AWS spend)",
        "live_status_label": "simulated-offline",
        "template_digest_sha256": template_digest(LAB_ROOT / "infra" / "template.yaml"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
        "summary": {"passed": all(c["pass"] for c in checks), "check_count": len(checks)},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate AgentCore Equipment Checkout Desk")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    run_id = ensure_run_id(args.run_id)
    if not args.offline:
        if not inventory_path(LAB_ROOT, run_id).exists():
            print("ERROR: no live run inventory found. Pass --offline for simulated validation.", file=sys.stderr)
            return 2
        import boto3
        from src.desk_engine import run_live_validation

        from shared.aws_labs_core.lifecycle import read_inventory

        inv = read_inventory(LAB_ROOT, run_id)
        ac = boto3.client("bedrock-agentcore", region_name=inv.get("region", "us-west-2"))
        checks = run_live_validation(harness_arn=inv["outputs"]["HarnessArn"], agentcore_client=ac)
        print(json.dumps({"lab": "agentcore", "mode": "live", "checks": checks, "passed": all(c["pass"] for c in checks)}, indent=2))
        return 0 if all(c["pass"] for c in checks) else 1
    receipt = run_offline(run_id)
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0 if receipt["summary"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
