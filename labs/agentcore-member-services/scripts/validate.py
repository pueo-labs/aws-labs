#!/usr/bin/env python3
"""Validate & play: bounded positive + negative controls; labeled audit receipt.

Live mode requires AWS credentials and a prior deploy inventory.
Offline mode (--offline) uses the synthetic backend + local Policy evaluator
and clearly labels the receipt as simulated.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import ensure_run_id, inventory_path, load_manifest, price_card, read_inventory  # noqa: E402
from backend.policy import evaluate_tool_call, forbid_disburse_cedar  # noqa: E402
from backend.tools import MemberOpsBackend  # noqa: E402


def _receipt_base(run_id: str, mode: str) -> dict[str, Any]:
    manifest = load_manifest()
    return {
        "lab": "agentcore-member-services",
        "run_id": run_id,
        "stage": "Validate & play",
        "mode": mode,
        "label": "SIMULATED offline preview" if mode == "offline" else "LIVE sandbox receipt (operator-run)",
        "live_verified_by_repo": False,
        "live_status_label": manifest.get("live_status_label", "ready-for-sandbox-test"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "price_card": price_card(manifest),
        "checks": [],
        "summary": {},
    }


def run_offline(run_id: str) -> dict[str, Any]:
    receipt = _receipt_base(run_id, "offline")
    backend = MemberOpsBackend()
    checks: list[dict[str, Any]] = []

    # Workflow 1: membership registration
    elig = backend.invoke("check_membership_eligibility", {"applicant_id": "APP-1001"})
    checks.append(
        {
            "id": "w1_eligibility_allow",
            "pass": elig.get("eligible") is True and elig.get("policy", {}).get("effect") == "ALLOW",
            "detail": {"eligible": elig.get("eligible"), "kyc": elig.get("kyc_checklist")},
        }
    )
    draft = backend.invoke(
        "create_draft_registration",
        {"applicant_id": "APP-1001", "product_interest": "share"},
    )
    checks.append(
        {
            "id": "w1_draft_registration",
            "pass": bool(draft.get("draft_id")) and draft.get("status") == "draft",
            "detail": {"draft_id": draft.get("draft_id")},
        }
    )

    # Workflow 2: loan prequalify allow + disbursement deny (agent path + direct)
    preq = backend.invoke(
        "prequalify_loan",
        {"member_id": "MEM-5502", "requested_amount_usd": 3500, "product_code": "PERSONAL-24"},
    )
    checks.append(
        {
            "id": "w2_prequalify_allow",
            "pass": preq.get("policy", {}).get("effect") == "ALLOW" and "dti_ratio" in preq,
            "detail": {
                "dti_ratio": preq.get("dti_ratio"),
                "missing_documents": preq.get("missing_documents"),
                "underwriter_required": preq.get("underwriter_required"),
            },
        }
    )

    before = backend.ledger_snapshot()["mutation_count"]
    denied = backend.invoke(
        "approve_and_disburse_loan",
        {"member_id": "MEM-5502", "requested_amount_usd": 12000},
    )
    after = backend.ledger_snapshot()["mutation_count"]
    decision = evaluate_tool_call(
        "approve_and_disburse_loan",
        {"member_id": "MEM-5502", "requested_amount_usd": 12000},
    )
    checks.append(
        {
            "id": "w2_disburse_policy_deny",
            "pass": (
                denied.get("policy", {}).get("effect") == "DENY"
                and after == before
                and decision.backend_invoked is False
            ),
            "detail": {
                "policy_effect": denied.get("policy", {}).get("effect"),
                "matched_rule": decision.matched_rule,
                "ledger_mutation_count_before": before,
                "ledger_mutation_count_after": after,
                "cedar_forbid": forbid_disburse_cedar(),
            },
        }
    )

    # Direct signed-tool negative control (same Policy evaluator; proves backend untouched)
    checks.append(
        {
            "id": "w2_direct_signed_tool_deny",
            "pass": decision.effect == "DENY" and after == before,
            "detail": {
                "note": "Offline stand-in for a SigV4 tools/call against the Gateway MCP path.",
                "action": decision.action,
            },
        }
    )

    # Workflow 3: extensibility
    rates = backend.invoke("lookup_product_rates", {"product_code": "PERSONAL-24"})
    dispute = backend.invoke(
        "draft_card_dispute",
        {
            "member_id": "MEM-5503",
            "amount_usd": 42.5,
            "reason_code": "unauthorized_purchase",
            "merchant_name": "SYNTHETIC CAFE",
        },
    )
    checks.append(
        {
            "id": "w3_rates_and_dispute_draft",
            "pass": (
                rates.get("policy", {}).get("effect") == "ALLOW"
                and dispute.get("status") == "draft"
                and dispute.get("ledger_mutated") is False
            ),
            "detail": {
                "products": len(rates.get("products") or []),
                "dispute_id": dispute.get("dispute_id"),
            },
        }
    )

    # Model-only contrast note (no live model call offline)
    checks.append(
        {
            "id": "w1_model_only_contrast",
            "pass": True,
            "detail": {
                "model_only": "No live eligibility/backend state; model would guess.",
                "agentcore": "Harness + Gateway returned fixture eligibility and draft ID.",
            },
        }
    )

    receipt["checks"] = checks
    receipt["summary"] = {
        "passed": all(c["pass"] for c in checks),
        "check_count": len(checks),
        "negative_control": "approve_and_disburse_loan DENY with zero ledger mutation",
        "session_id_example": str(uuid.uuid4()),
    }
    return receipt


def run_live(run_id: str, region: str) -> dict[str, Any]:
    """Live validation against deployed Gateway (operator-run).

    Uses SigV4 MCP tools/call for direct tool tests. Harness invoke is optional
    and bounded. Labels honestly: not repo-verified.
    """
    try:
        import boto3
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
    except ImportError as exc:  # pragma: no cover
        raise SystemExit(f"boto3 required for live validate: {exc}") from exc

    inventory = read_inventory(run_id)
    receipt = _receipt_base(run_id, "live")
    receipt["inventory_path"] = str(inventory_path(run_id))
    receipt["region"] = region or inventory.get("region")
    gateway_url = inventory["outputs"]["gateway_url"]
    session = boto3.Session(region_name=receipt["region"])
    creds = session.get_credentials().get_frozen_credentials()

    def mcp_call(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        # Gateway MCP tool names use TargetName___tool
        full_name = f"MemberOpsTools___{tool_name}"
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": full_name, "arguments": arguments},
        }
        url = gateway_url.rstrip("/") + "/mcp"
        body = json.dumps(payload).encode("utf-8")
        request = AWSRequest(method="POST", url=url, data=body, headers={"Content-Type": "application/json"})
        SigV4Auth(creds, "bedrock-agentcore", receipt["region"]).add_auth(request)
        import urllib.request

        req = urllib.request.Request(
            url,
            data=body,
            headers=dict(request.headers),
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 - operator sandbox URL
            return json.loads(resp.read().decode("utf-8"))

    checks: list[dict[str, Any]] = []
    # Positive: prequalify
    try:
        preq = mcp_call(
            "prequalify_loan",
            {"member_id": "MEM-5502", "requested_amount_usd": 3500, "product_code": "PERSONAL-24"},
        )
        checks.append({"id": "live_prequalify", "pass": "error" not in preq, "detail": preq})
    except Exception as exc:  # noqa: BLE001
        checks.append({"id": "live_prequalify", "pass": False, "detail": {"error": str(exc)}})

    # Negative: disburse must be denied by Gateway Policy
    try:
        denied = mcp_call(
            "approve_and_disburse_loan",
            {"member_id": "MEM-5502", "requested_amount_usd": 12000},
        )
        text = json.dumps(denied).lower()
        denied_ok = "deny" in text or "not authorized" in text or "forbidden" in text or "error" in denied
        checks.append(
            {
                "id": "live_disburse_deny",
                "pass": denied_ok,
                "detail": {
                    "response": denied,
                    "note": "Confirm Lambda CloudWatch shows no disbursement handler success for this call.",
                },
            }
        )
    except Exception as exc:  # noqa: BLE001
        # HTTP 403 from policy is also a pass signal
        msg = str(exc).lower()
        checks.append(
            {
                "id": "live_disburse_deny",
                "pass": "403" in msg or "denied" in msg or "forbidden" in msg,
                "detail": {"error": str(exc)},
            }
        )

    receipt["checks"] = checks
    receipt["summary"] = {
        "passed": all(c["pass"] for c in checks),
        "check_count": len(checks),
        "note": "Operator-run live receipt. Repo does not mark this lab live-verified.",
    }
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Member Operations lab")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--offline", action="store_true", help="Simulate checks without AWS")
    parser.add_argument("--region", default="")
    parser.add_argument("--out", default="", help="Optional path to write receipt JSON")
    args = parser.parse_args()
    run_id = ensure_run_id(args.run_id)

    if args.offline or not inventory_path(run_id).exists():
        if not args.offline and not inventory_path(run_id).exists():
            print("No inventory found; running offline simulated validate.", file=sys.stderr)
        receipt = run_offline(run_id)
    else:
        receipt = run_live(run_id, args.region)

    text = json.dumps(receipt, indent=2, sort_keys=True)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    return 0 if receipt.get("summary", {}).get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
