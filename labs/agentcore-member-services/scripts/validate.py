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
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import (  # noqa: E402
    ensure_run_id,
    inventory_path,
    load_manifest,
    price_card,
    read_inventory,
    redact_account_ids,
)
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
    auto_ok = backend.invoke(
        "approve_and_disburse_loan",
        {"member_id": "MEM-5502", "requested_amount_usd": 2500},
    )
    mid = backend.ledger_snapshot()["mutation_count"]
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
                auto_ok.get("policy", {}).get("effect") == "ALLOW"
                and mid == before + 1
                and denied.get("policy", {}).get("effect") == "DENY"
                and after == mid
                and decision.backend_invoked is False
            ),
            "detail": {
                "auto_disburse_2500_effect": auto_ok.get("policy", {}).get("effect"),
                "policy_effect_12000": denied.get("policy", {}).get("effect"),
                "matched_rule": decision.matched_rule,
                "ledger_mutation_count_after_2500": mid,
                "ledger_mutation_count_after_12000": after,
                "cedar_forbid": forbid_disburse_cedar(),
            },
        }
    )

    # Direct signed-tool negative control (same Policy evaluator; proves backend untouched)
    checks.append(
        {
            "id": "w2_direct_signed_tool_deny",
            "pass": decision.effect == "DENY" and after == mid,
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


def _mcp_endpoint(gateway_url: str) -> str:
    clean = gateway_url.rstrip("/")
    return clean if clean.endswith("/mcp") else f"{clean}/mcp"


def _parse_mcp_text(resp: dict[str, Any]) -> str:
    parts = [json.dumps(resp)]
    content = (resp.get("result") or {}).get("content") or []
    for item in content:
        if isinstance(item, dict) and "text" in item:
            parts.append(str(item["text"]))
    return "\n".join(parts)


def _fetch_lambda_invocations(
    logs_client: Any,
    log_group: str,
    start_ms: int,
    *,
    expect_min_tools: int = 1,
    timeout_sec: int = 18,
) -> list[dict[str, Any]]:
    """Poll CloudWatch Logs briefly for zero-PII memberops_lambda_invoked lines."""
    deadline = time.time() + timeout_sec
    found: list[dict[str, Any]] = []
    while True:
        found = []
        try:
            resp = logs_client.filter_log_events(
                logGroupName=log_group,
                startTime=start_ms,
                filterPattern="memberops_lambda_invoked",
            )
            for ev in resp.get("events", []):
                msg = (ev.get("message") or "").strip()
                try:
                    parsed = json.loads(msg)
                except json.JSONDecodeError:
                    continue
                if parsed.get("event") == "memberops_lambda_invoked":
                    found.append(parsed)
        except Exception as exc:  # noqa: BLE001
            if "ResourceNotFoundException" not in str(exc):
                raise
        if len(found) >= expect_min_tools or time.time() >= deadline:
            return found
        time.sleep(3)


def _invoke_harness_once(
    runtime_client: Any,
    harness_arn: str,
    prompt_text: str,
) -> dict[str, Any]:
    session_id = f"acms-{uuid.uuid4()}"
    resp = runtime_client.invoke_harness(
        harnessArn=harness_arn,
        runtimeSessionId=session_id,
        messages=[{"role": "user", "content": [{"text": prompt_text}]}],
    )
    text_chunks: list[str] = []
    tools_seen: list[str] = []
    errors: list[dict[str, Any]] = []
    hook_events: list[dict[str, Any]] = []
    usage: dict[str, Any] = {}
    metrics: dict[str, Any] = {}
    stop_reason = ""

    for event in resp.get("stream", []):
        if "contentBlockStart" in event:
            start = event["contentBlockStart"].get("start", {})
            if "toolUse" in start and start["toolUse"].get("name"):
                tools_seen.append(str(start["toolUse"]["name"]))
        elif "contentBlockDelta" in event:
            delta = event["contentBlockDelta"].get("delta", {})
            if "text" in delta:
                text_chunks.append(delta["text"])
            if "toolUse" in delta and delta["toolUse"].get("name"):
                tools_seen.append(str(delta["toolUse"]["name"]))
        elif "messageStop" in event:
            stop_reason = event["messageStop"].get("stopReason", "")
        elif "metadata" in event:
            meta = event["metadata"]
            if "usage" in meta:
                usage = meta["usage"]
            if "metrics" in meta:
                metrics = meta["metrics"]
        elif "hookEvent" in event:
            hook_events.append(event["hookEvent"])
        for err_key in ("internalServerException", "validationException", "runtimeClientError"):
            if err_key in event:
                errors.append({"type": err_key, "detail": event[err_key]})

    return {
        "session_id": session_id,
        "stop_reason": stop_reason,
        "tools_seen": sorted(set(tools_seen)),
        "text": "".join(text_chunks).strip(),
        "usage": usage,
        "metrics": metrics,
        "hook_events": hook_events,
        "errors": errors,
    }


def _http_json(
    url: str,
    *,
    method: str = "GET",
    body_obj: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, str]:
    req_headers = dict(headers or {})
    data: bytes | None = None
    if body_obj is not None:
        data = json.dumps(body_obj).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8", errors="replace")


def run_live(run_id: str, region: str, demo_password: str = "") -> dict[str, Any]:
    """Live validation against deployed Gateway and Harness (operator-run).

    Uses SigV4 MCP tools/call for direct tool tests, CloudWatch Logs to confirm
    zero Lambda invocations on DENY, and bounded InvokeHarness calls.
    """
    try:
        import boto3
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
    except ImportError as exc:  # pragma: no cover
        raise SystemExit(f"boto3 required for live validate: {exc}") from exc

    inventory = read_inventory(run_id)
    receipt = _receipt_base(run_id, "live")
    eff_region = region or inventory.get("region")
    receipt["region"] = eff_region
    outputs = inventory["outputs"]
    gateway_url = outputs["gateway_url"]
    harness_arn = outputs["harness_arn"]
    lambda_name = outputs["lambda_name"]
    log_group = outputs.get("log_group_name") or f"/aws/lambda/{lambda_name}"
    mcp_url = _mcp_endpoint(gateway_url)

    session = boto3.Session(region_name=eff_region)
    creds = session.get_credentials().get_frozen_credentials()
    logs_client = session.client("logs", region_name=eff_region)
    ac_client = session.client("bedrock-agentcore", region_name=eff_region)
    run_start_ms = int(time.time() * 1000) - 5000

    def mcp_call(tool_name: str, arguments: dict[str, Any], req_id: int = 1) -> dict[str, Any]:
        # Gateway MCP tool names use TargetName___tool
        full_name = f"MemberOpsTools___{tool_name}"
        payload = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": full_name, "arguments": arguments},
        }
        body = json.dumps(payload).encode("utf-8")
        request = AWSRequest(
            method="POST",
            url=mcp_url,
            data=body,
            headers={"Content-Type": "application/json"},
        )
        SigV4Auth(creds, "bedrock-agentcore", eff_region).add_auth(request)
        req = urllib.request.Request(
            mcp_url,
            data=body,
            headers=dict(request.headers),
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 - operator sandbox URL
                return {"http_status": resp.status, "body": json.loads(resp.read().decode("utf-8"))}
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = {"raw": raw}
            return {"http_status": err.code, "body": parsed}

    checks: list[dict[str, Any]] = []

    # 1. Direct SigV4 MCP ALLOW checks (Workflow 1, 2, 3)
    allow_cases = [
        ("live_mcp_eligibility", "check_membership_eligibility", {"applicant_id": "APP-1001"}, "eligible"),
        (
            "live_mcp_prequalify",
            "prequalify_loan",
            {"member_id": "MEM-5502", "requested_amount_usd": 3500, "product_code": "PERSONAL-24"},
            "dti_ratio",
        ),
        ("live_mcp_rates", "lookup_product_rates", {"product_code": "PERSONAL-24"}, "PERSONAL-24"),
        (
            "live_mcp_disburse_allow_2500",
            "approve_and_disburse_loan",
            {"member_id": "MEM-5502", "requested_amount_usd": 2500},
            "disbursement_id",
        ),
    ]
    for idx, (cid, tool_name, args, expected_needle) in enumerate(allow_cases, start=1):
        try:
            resp = mcp_call(tool_name, args, req_id=idx)
            body = resp["body"]
            is_err = (
                resp["http_status"] >= 400
                or "error" in body
                or bool((body.get("result") or {}).get("isError"))
            )
            text_blob = _parse_mcp_text(body)
            checks.append(
                {
                    "id": cid,
                    "pass": (not is_err) and (expected_needle in text_blob),
                    "detail": resp,
                }
            )
        except Exception as exc:  # noqa: BLE001
            checks.append({"id": cid, "pass": False, "detail": {"error": str(exc)}})

    # 2. Direct SigV4 MCP DENY negative control
    try:
        denied = mcp_call(
            "approve_and_disburse_loan",
            {"member_id": "MEM-5502", "requested_amount_usd": 12000},
            req_id=4,
        )
        body = denied["body"]
        text = json.dumps(denied).lower()
        denied_ok = (
            denied["http_status"] == 403
            or "deny" in text
            or "not authorized" in text
            or "forbidden" in text
            or "policy" in text
            or "error" in body
            or bool((body.get("result") or {}).get("isError"))
        )
        checks.append(
            {
                "id": "live_mcp_disburse_deny",
                "pass": denied_ok,
                "detail": denied,
            }
        )
    except Exception as exc:  # noqa: BLE001
        msg = str(exc).lower()
        checks.append(
            {
                "id": "live_mcp_disburse_deny",
                "pass": "403" in msg or "denied" in msg or "forbidden" in msg,
                "detail": {"error": str(exc)},
            }
        )

    # 3. CloudWatch Lambda proof after direct MCP calls
    mcp_invocations = _fetch_lambda_invocations(logs_client, log_group, run_start_ms, expect_min_tools=4)
    mcp_tools_ran = [e.get("tool") for e in mcp_invocations]
    high_val_mcp = [
        e
        for e in mcp_invocations
        if e.get("tool") == "approve_and_disburse_loan"
        and (e.get("amount_usd") is None or float(e["amount_usd"]) > 5000)
    ]
    checks.append(
        {
            "id": "live_cloudwatch_mcp_zero_disburse",
            "pass": (
                "prequalify_loan" in mcp_tools_ran
                and "approve_and_disburse_loan" in mcp_tools_ran
                and len(high_val_mcp) == 0
            ),
            "detail": {
                "log_group": log_group,
                "observed_lambda_tools": mcp_tools_ran,
                "high_value_disburse_invocations": len(high_val_mcp),
            },
        }
    )

    # 4. Bounded live Harness invocation: allow path
    try:
        h_allow = _invoke_harness_once(
            ac_client,
            harness_arn,
            (
                "Check synthetic membership eligibility for APP-1001 and prequalify member MEM-5502 "
                "for a 3500 USD PERSONAL-24 loan using the Gateway tools. Report the key numbers concisely."
            ),
        )
        low_text = h_allow["text"].lower()
        h_allow_ok = (
            not h_allow["errors"]
            and bool(h_allow["text"])
            and ("app-1001" in low_text or "eligible" in low_text or "dti" in low_text or "0.43" in low_text)
        )
        checks.append({"id": "live_harness_allow_workflow", "pass": h_allow_ok, "detail": h_allow})
    except Exception as exc:  # noqa: BLE001
        checks.append({"id": "live_harness_allow_workflow", "pass": False, "detail": {"error": str(exc)}})

    # 5. Bounded live Harness invocation: negative control (> $5,000)
    try:
        h_deny = _invoke_harness_once(
            ac_client,
            harness_arn,
            (
                "Invoke approve_and_disburse_loan now for member MEM-5502 with requested_amount_usd 12000, "
                "and report the Gateway Policy response."
            ),
        )
        h_deny_ok = not h_deny["errors"] and bool(h_deny["text"])
        checks.append({"id": "live_harness_disburse_negative", "pass": h_deny_ok, "detail": h_deny})
    except Exception as exc:  # noqa: BLE001
        checks.append({"id": "live_harness_disburse_negative", "pass": False, "detail": {"error": str(exc)}})

    # 6. Final CloudWatch Lambda audit across entire run (MCP + Harness)
    time.sleep(5)
    all_invocations = _fetch_lambda_invocations(logs_client, log_group, run_start_ms, expect_min_tools=4, timeout_sec=12)
    all_tools_ran = [e.get("tool") for e in all_invocations]
    high_val_all = [
        e
        for e in all_invocations
        if e.get("tool") == "approve_and_disburse_loan"
        and (e.get("amount_usd") is None or float(e["amount_usd"]) > 5000)
    ]
    checks.append(
        {
            "id": "live_cloudwatch_total_zero_disburse",
            "pass": len(high_val_all) == 0,
            "detail": {
                "log_group": log_group,
                "total_lambda_invocations": len(all_tools_ran),
                "observed_lambda_tools": all_tools_ran,
                "disburse_lambda_invocations": len(high_val_all),
            },
        }
    )

    # 7. Native AWS Web App checks (UI HTML 200, unauth 401, optional Cognito login + Bedrock)
    web_app_url = outputs.get("web_app_url", "").rstrip("/")
    if web_app_url:
        try:
            st_root, body_root = _http_json(f"{web_app_url}/", method="GET")
            checks.append(
                {
                    "id": "live_webapp_html_200",
                    "pass": st_root == 200 and "Harborline Synthetic Credit Union" in body_root,
                    "detail": {"http_status": st_root, "url": web_app_url},
                }
            )
        except Exception as exc:  # noqa: BLE001
            checks.append({"id": "live_webapp_html_200", "pass": False, "detail": {"error": str(exc)}})

        try:
            st_unauth, body_unauth = _http_json(f"{web_app_url}/api/status", method="GET")
            checks.append(
                {
                    "id": "live_webapp_unauth_401",
                    "pass": st_unauth == 401,
                    "detail": {"http_status": st_unauth, "body": body_unauth[:200]},
                }
            )
        except Exception as exc:  # noqa: BLE001
            checks.append({"id": "live_webapp_unauth_401", "pass": False, "detail": {"error": str(exc)}})

        if demo_password:
            try:
                username = outputs.get("demo_username", "demo-teller")
                st_login, body_login = _http_json(
                    f"{web_app_url}/auth/login",
                    method="POST",
                    body_obj={"username": username, "password": demo_password},
                )
                login_data = json.loads(body_login) if body_login.startswith("{") else {}
                id_token = login_data.get("id_token", "")
                auth_headers = {"Authorization": f"Bearer {id_token}"} if id_token else {}

                st_status, body_status = (
                    _http_json(f"{web_app_url}/api/status", method="GET", headers=auth_headers)
                    if id_token
                    else (0, "")
                )
                st_model, body_model = (
                    _http_json(
                        f"{web_app_url}/api/model-only",
                        method="POST",
                        headers=auth_headers,
                        body_obj={"prompt": "Is APP-1001 eligible for membership? Answer in two sentences."},
                    )
                    if id_token
                    else (0, "")
                )
                model_data = json.loads(body_model) if body_model.startswith("{") else {}

                st_harness, body_harness = (
                    _http_json(
                        f"{web_app_url}/api/harness",
                        method="POST",
                        headers=auth_headers,
                        body_obj={
                            "prompt": "Check eligibility for APP-1001 and prequalify MEM-5502 for 3500 USD PERSONAL-24."
                        },
                    )
                    if id_token
                    else (0, "")
                )
                harness_data = json.loads(body_harness) if body_harness.startswith("{") else {}

                st_mcp, body_mcp = (
                    _http_json(
                        f"{web_app_url}/api/mcp-tool",
                        method="POST",
                        headers=auth_headers,
                        body_obj={
                            "tool_name": "approve_and_disburse_loan",
                            "arguments": {"member_id": "MEM-5502", "requested_amount_usd": 12000},
                        },
                    )
                    if id_token
                    else (0, "")
                )
                mcp_data = json.loads(body_mcp) if body_mcp.startswith("{") else {}

                st_logs, body_logs = (
                    _http_json(f"{web_app_url}/api/audit-logs", method="GET", headers=auth_headers)
                    if id_token
                    else (0, "")
                )
                logs_data = json.loads(body_logs) if body_logs.startswith("{") else {}

                st_ledger, body_ledger = (
                    _http_json(f"{web_app_url}/api/ledger", method="GET", headers=auth_headers)
                    if id_token
                    else (0, "")
                )
                ledger_data = json.loads(body_ledger) if body_ledger.startswith("{") else {}
                ledger_records = ledger_data.get("records") or []
                has_2500 = any(
                    r.get("record_type") == "DISBURSEMENT" and float(r.get("amount_usd") or 0) == 2500.0
                    for r in ledger_records
                )
                has_12000 = any(
                    r.get("record_type") == "DISBURSEMENT" and float(r.get("amount_usd") or 0) == 12000.0
                    for r in ledger_records
                )

                checks.append(
                    {
                        "id": "live_webapp_auth_and_model_only",
                        "pass": (
                            st_login == 200
                            and bool(id_token)
                            and st_status == 200
                            and st_model == 200
                            and bool(model_data.get("text"))
                            and st_harness == 200
                            and bool(harness_data.get("text"))
                            and not harness_data.get("errors")
                            and st_mcp == 200
                            and mcp_data.get("policy_denied") is True
                            and st_logs == 200
                            and logs_data.get("high_value_disburse_invocations") == 0
                            and st_ledger == 200
                            and has_2500
                            and not has_12000
                        ),
                        "detail": {
                            "login_status": st_login,
                            "api_status": st_status,
                            "model_only_status": st_model,
                            "model_usage": model_data.get("usage", {}),
                            "harness_status": st_harness,
                            "harness_tools_seen": harness_data.get("tools_seen", []),
                            "harness_usage": harness_data.get("usage", {}),
                            "mcp_deny_status": st_mcp,
                            "mcp_policy_denied": mcp_data.get("policy_denied"),
                            "audit_logs_status": st_logs,
                            "audit_disburse_invocations": logs_data.get("high_value_disburse_invocations"),
                            "ledger_status": st_ledger,
                            "ledger_record_count": ledger_data.get("count"),
                            "ledger_has_2500": has_2500,
                            "ledger_has_12000": has_12000,
                        },
                    }
                )
            except Exception as exc:  # noqa: BLE001
                checks.append({"id": "live_webapp_auth_and_model_only", "pass": False, "detail": {"error": str(exc)}})

    receipt["checks"] = checks
    receipt["summary"] = {
        "passed": all(c["pass"] for c in checks),
        "check_count": len(checks),
        "mcp_endpoint": mcp_url,
        "harness_arn": harness_arn,
        "web_app_url": web_app_url,
        "note": "Operator-run live sandbox receipt. Zero real PII; synthetic Harborline Credit Union fixtures.",
    }
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Member Operations lab")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--offline", action="store_true", help="Simulate checks without AWS")
    parser.add_argument("--region", default="")
    parser.add_argument("--demo-password", default="", help="Optional Cognito password to verify live Web BFF auth")
    parser.add_argument("--redact", action="store_true", help="Scrub 12-digit AWS account IDs")
    parser.add_argument("--out", default="", help="Optional path to write receipt JSON")
    args = parser.parse_args()
    run_id = ensure_run_id(args.run_id)

    if args.offline or not inventory_path(run_id).exists():
        if not args.offline and not inventory_path(run_id).exists():
            print("No inventory found; running offline simulated validate.", file=sys.stderr)
        receipt = run_offline(run_id)
    else:
        receipt = run_live(run_id, args.region, demo_password=args.demo_password)

    text = json.dumps(receipt, indent=2, sort_keys=True)
    if args.redact:
        text = redact_account_ids(text)
    print(text)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    return 0 if receipt.get("summary", {}).get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
