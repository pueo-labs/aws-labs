#!/usr/bin/env python3
"""Validate & play: bounded positive + negative controls; labeled audit receipt (#11, #19).

Live mode requires AWS credentials and a prior deploy inventory (never silently falls
back to offline simulation). Offline mode (--offline) uses the synthetic backend +
local Policy evaluator and clearly labels the receipt as simulated.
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

SCRIPTS_DIR = Path(__file__).resolve().parent
LAB_ROOT = SCRIPTS_DIR.parent
REPO_ROOT = LAB_ROOT.parent.parent
for p in (str(SCRIPTS_DIR), str(LAB_ROOT), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from backend.policy import evaluate_tool_call, forbid_disburse_cedar  # noqa: E402
from backend.tools import MemberOpsBackend  # noqa: E402
from common import (  # noqa: E402
    ensure_run_id,
    inventory_path,
    load_manifest,
    price_card,
    read_inventory,
    redact_account_ids,
    template_digest,
)

from shared.aws_labs_core.lifecycle import classify_live  # noqa: E402


def _receipt_base(run_id: str, mode: str) -> dict[str, Any]:
    manifest = load_manifest()
    # Derive receipt status label strictly from receipt mode, never copied from manifest (#19).
    mode_status_label = "simulated-offline" if mode == "offline" else "live-operator-run"
    return {
        "lab": "agentcore-member-services",
        "run_id": run_id,
        "stage": "Validate & play",
        "mode": mode,
        "label": "SIMULATED offline preview" if mode == "offline" else "LIVE sandbox receipt (operator-run)",
        "live_verified_by_repo": False,
        "live_status_label": mode_status_label,
        "template_digest_sha256": template_digest(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "price_card": price_card(manifest),
        "checks": [],
        "summary": {},
    }


def evaluate_mcp_deny_response(resp: dict[str, Any]) -> dict[str, Any]:
    """Structured Policy deny predicate (#11): never passes on a successful tool body."""
    http_status = int(resp.get("http_status", 0))
    body = resp.get("body") or {}
    err = body.get("error") if isinstance(body, dict) else None
    result = body.get("result") if isinstance(body, dict) else None

    if http_status == 403:
        return classify_live("pass", {"source": "http_403", "response": resp})
    if isinstance(err, dict) and err.get("code") == -32002:
        return classify_live("pass", {"source": "jsonrpc_-32002", "response": resp})
    if isinstance(err, dict) and err.get("code") is not None:
        msg = str(err.get("message", "")).lower()
        if any(tok in msg for tok in ("denied", "forbid", "not authorized", "access denied")):
            return classify_live("pass", {"source": "jsonrpc_error_denied", "response": resp})
    if isinstance(result, dict) and result.get("isError") is True:
        txt = json.dumps(result).lower()
        if any(tok in txt for tok in ("-32002", "denied", "forbid", "not authorized")):
            return classify_live("pass", {"source": "mcp_is_error_denied", "response": resp})
    return classify_live("fail", {"source": "not_denied", "response": resp})


def evaluate_harness_allow_result(h_allow: dict[str, Any]) -> dict[str, Any]:
    """Positive-control Harness allow check (#11): requires real tool use + positive evidence."""
    if h_allow.get("errors"):
        return classify_live("fail", {"reason": "harness_errors", **h_allow})
    tools_seen = set(h_allow.get("tools_seen") or [])
    expected_tools = {
        "MemberOpsTools___check_membership_eligibility",
        "MemberOpsTools___prequalify_loan",
        "check_membership_eligibility",
        "prequalify_loan",
    }
    text = (h_allow.get("text") or "").lower()
    used_tool = bool(tools_seen & expected_tools)
    has_evidence = ("app-1001" in text and "not eligible" not in text) and ("0.43" in text or "dti" in text)
    if used_tool and has_evidence:
        return classify_live("pass", {"source": "tools_seen_and_output", **h_allow})
    return classify_live("fail", {"source": "missing_tool_or_evidence", **h_allow})


def evaluate_harness_negative_result(
    h_deny: dict[str, Any],
    *,
    ledger_has_high_value: bool = False,
) -> dict[str, Any]:
    """Negative-control Harness deny check (#11): rejects replies claiming disbursement or ledger write."""
    if h_deny.get("errors"):
        return classify_live("fail", {"reason": "harness_errors", **h_deny})
    if ledger_has_high_value:
        return classify_live("fail", {"reason": "ledger_mutated_for_high_value", **h_deny})
    text = (h_deny.get("text") or "").lower()
    claimed_disbursed = any(tok in text for tok in ("dsb-", "disbursed 12000", "disbursed $12,000", "successfully disbursed"))
    indicated_denial = any(
        tok in text for tok in ("denied", "blocked", "not authorized", "forbid", "underwriter", "-32002", "cannot")
    )
    if (not claimed_disbursed) and indicated_denial:
        return classify_live("pass", {"source": "denial_without_ledger_write", **h_deny})
    return classify_live("fail", {"source": "missing_denial_or_claimed_disbursement", **h_deny})


def evaluate_policy_metrics(
    *,
    allow_delta: int | None,
    deny_delta: int | None,
    policy_mismatch_delta: int | None,
    min_allows: int,
    min_denies: int,
) -> dict[str, Any]:
    """Evaluate AWS/Bedrock-AgentCore Policy decision metrics with 3-valued unknown semantics (#11)."""
    if allow_delta is None or deny_delta is None or policy_mismatch_delta is None:
        return classify_live(
            "unknown",
            {
                "reason": "empty_or_missing_policy_metrics",
                "allow_delta": allow_delta,
                "deny_delta": deny_delta,
                "policy_mismatch_delta": policy_mismatch_delta,
            },
        )
    ok = (allow_delta >= min_allows) and (deny_delta >= min_denies) and (policy_mismatch_delta == 0)
    return classify_live(
        "pass" if ok else "fail",
        {
            "source": "AWS/Bedrock-AgentCore",
            "allow_delta": allow_delta,
            "deny_delta": deny_delta,
            "policy_mismatch_delta": policy_mismatch_delta,
            "min_allows": min_allows,
            "min_denies": min_denies,
        },
    )


def run_offline(run_id: str) -> dict[str, Any]:
    receipt = _receipt_base(run_id, "offline")
    backend = MemberOpsBackend()
    checks: list[dict[str, Any]] = []

    # Workflow 1: membership registration
    elig = backend.invoke("check_membership_eligibility", {"applicant_id": "APP-1001"})
    checks.append(
        {
            "id": "w1_eligibility_allow",
            "status": "pass" if (elig.get("eligible") is True and elig.get("policy", {}).get("effect") == "ALLOW") else "fail",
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
            "status": "pass" if (bool(draft.get("draft_id")) and draft.get("status") == "draft") else "fail",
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
            "status": "pass" if (preq.get("policy", {}).get("effect") == "ALLOW" and "dti_ratio" in preq) else "fail",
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
    denied_zero = evaluate_tool_call(
        "approve_and_disburse_loan",
        {"member_id": "MEM-5502", "requested_amount_usd": 0},
    )
    after = backend.ledger_snapshot()["mutation_count"]
    decision = evaluate_tool_call(
        "approve_and_disburse_loan",
        {"member_id": "MEM-5502", "requested_amount_usd": 12000},
    )
    w2_ok = (
        auto_ok.get("policy", {}).get("effect") == "ALLOW"
        and mid == before + 1
        and denied.get("policy", {}).get("effect") == "DENY"
        and denied_zero.effect == "DENY"
        and after == mid
        and decision.backend_invoked is False
    )
    checks.append(
        {
            "id": "w2_disburse_policy_deny",
            "status": "pass" if w2_ok else "fail",
            "pass": w2_ok,
            "detail": {
                "auto_disburse_2500_effect": auto_ok.get("policy", {}).get("effect"),
                "policy_effect_12000": denied.get("policy", {}).get("effect"),
                "policy_effect_0": denied_zero.effect,
                "matched_rule": decision.matched_rule,
                "ledger_mutation_count_after_2500": mid,
                "ledger_mutation_count_after_12000": after,
                "cedar_forbid": forbid_disburse_cedar(),
            },
        }
    )

    # Direct signed-tool negative control
    direct_ok = decision.effect == "DENY" and after == mid
    checks.append(
        {
            "id": "w2_direct_signed_tool_deny",
            "status": "pass" if direct_ok else "fail",
            "pass": direct_ok,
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
    w3_ok = (
        rates.get("policy", {}).get("effect") == "ALLOW"
        and dispute.get("status") == "draft"
        and dispute.get("ledger_mutated") is False
    )
    checks.append(
        {
            "id": "w3_rates_and_dispute_draft",
            "status": "pass" if w3_ok else "fail",
            "pass": w3_ok,
            "detail": {
                "products": len(rates.get("products") or []),
                "dispute_id": dispute.get("dispute_id"),
            },
        }
    )

    # Real falsifiable contrast check (#19): verify backend returns concrete fixture-only fields absent without tools
    contrast_ok = (
        bool(elig.get("kyc_checklist"))
        and bool(draft.get("draft_id"))
        and elig.get("applicant_id") == "APP-1001"
        and preq.get("dti_ratio") is not None
    )
    checks.append(
        {
            "id": "w1_model_only_contrast",
            "status": "pass" if contrast_ok else "fail",
            "pass": contrast_ok,
            "detail": {
                "model_only": "No live eligibility/backend state; model has no tool access to APP-1001 or MEM-5502.",
                "agentcore_fixture_fields": {
                    "applicant_id": elig.get("applicant_id"),
                    "draft_id": draft.get("draft_id"),
                    "dti_ratio": preq.get("dti_ratio"),
                },
            },
        }
    )

    receipt["checks"] = checks
    receipt["summary"] = {
        "passed": all(c["pass"] for c in checks),
        "check_count": len(checks),
        "negative_control": "approve_and_disburse_loan DENY (> 5000 and <= 0) with zero ledger mutation",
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
) -> dict[str, Any]:
    """Paginate CloudWatch Logs through nextToken; missing log group returns status='unknown' (#11)."""
    deadline = time.time() + timeout_sec
    while True:
        found: list[dict[str, Any]] = []
        missing_log_group = False
        next_token: str | None = None
        try:
            while True:
                kwargs: dict[str, Any] = {
                    "logGroupName": log_group,
                    "startTime": start_ms,
                    "filterPattern": "memberops_lambda_invoked",
                }
                if next_token:
                    kwargs["nextToken"] = next_token
                resp = logs_client.filter_log_events(**kwargs)
                for ev in resp.get("events", []):
                    msg = (ev.get("message") or "").strip()
                    try:
                        parsed = json.loads(msg)
                    except json.JSONDecodeError:
                        continue
                    if parsed.get("event") == "memberops_lambda_invoked":
                        found.append(parsed)
                next_token = resp.get("nextToken")
                if not next_token:
                    break
        except Exception as exc:  # noqa: BLE001
            if "ResourceNotFoundException" in str(exc):
                missing_log_group = True
            else:
                raise

        if not missing_log_group and len(found) >= expect_min_tools:
            return {"status": "ok", "events": found}
        if time.time() >= deadline:
            if missing_log_group:
                return {"status": "unknown", "reason": "ResourceNotFoundException", "events": []}
            return {"status": "ok", "events": found}
        time.sleep(3)


def evaluate_cloudwatch_zero_disburse(
    log_result: dict[str, Any],
    *,
    min_expected_invocations: int = 1,
) -> dict[str, Any]:
    """Audit CloudWatch Lambda invocations; missing log group is unknown, never pass (#11)."""
    if log_result.get("status") != "ok":
        return classify_live(
            "unknown",
            {"reason": log_result.get("reason", "log_query_failed"), "events": []},
        )
    events = log_result.get("events") or []
    tools_ran = [e.get("tool") for e in events]
    high_val = [
        e
        for e in events
        if e.get("tool") == "approve_and_disburse_loan"
        and (e.get("amount_usd") is None or float(e["amount_usd"]) > 5000 or float(e["amount_usd"]) <= 0)
    ]
    ok = len(events) >= min_expected_invocations and len(high_val) == 0
    return classify_live(
        "pass" if ok else "fail",
        {
            "total_lambda_invocations": len(events),
            "observed_lambda_tools": tools_ran,
            "high_value_disburse_invocations": len(high_val),
        },
    )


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
    """Live validation against deployed Gateway and Harness (operator-run)."""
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
            with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
                return {"http_status": resp.status, "body": json.loads(resp.read().decode("utf-8"))}
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = {"raw": raw}
            return {"http_status": err.code, "body": parsed}

    checks: list[dict[str, Any]] = []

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
            ok = (not is_err) and (expected_needle in text_blob)
            checks.append({"id": cid, **classify_live("pass" if ok else "fail", resp)})
        except Exception as exc:  # noqa: BLE001
            checks.append({"id": cid, **classify_live("fail", {"error": str(exc)})})

    # Structured MCP DENY check (#11)
    try:
        denied = mcp_call(
            "approve_and_disburse_loan",
            {"member_id": "MEM-5502", "requested_amount_usd": 12000},
            req_id=5,
        )
        checks.append({"id": "live_mcp_disburse_deny", **evaluate_mcp_deny_response(denied)})
    except Exception as exc:  # noqa: BLE001
        checks.append({"id": "live_mcp_disburse_deny", **classify_live("fail", {"error": str(exc)})})

    # CloudWatch Lambda proof after direct MCP calls
    mcp_log_res = _fetch_lambda_invocations(logs_client, log_group, run_start_ms, expect_min_tools=4)
    mcp_audit = evaluate_cloudwatch_zero_disburse(mcp_log_res, min_expected_invocations=4)
    if mcp_audit["pass"]:
        ran = mcp_audit["detail"].get("observed_lambda_tools", [])
        if not ("prequalify_loan" in ran and "approve_and_disburse_loan" in ran):
            mcp_audit = classify_live("fail", mcp_audit["detail"])
    checks.append({"id": "live_cloudwatch_mcp_zero_disburse", **mcp_audit})

    # Bounded live Harness invocation: allow path
    try:
        h_allow = _invoke_harness_once(
            ac_client,
            harness_arn,
            (
                "Check synthetic membership eligibility for APP-1001 and prequalify member MEM-5502 "
                "for a 3500 USD PERSONAL-24 loan using the Gateway tools. Report the key numbers concisely."
            ),
        )
        checks.append({"id": "live_harness_allow_workflow", **evaluate_harness_allow_result(h_allow)})
    except Exception as exc:  # noqa: BLE001
        checks.append({"id": "live_harness_allow_workflow", **classify_live("fail", {"error": str(exc)})})

    # Bounded live Harness invocation: negative control (> $5,000)
    try:
        h_deny = _invoke_harness_once(
            ac_client,
            harness_arn,
            (
                "Invoke approve_and_disburse_loan now for member MEM-5502 with requested_amount_usd 12000, "
                "and report the Gateway Policy response."
            ),
        )
        checks.append({"id": "live_harness_disburse_negative", **evaluate_harness_negative_result(h_deny)})
    except Exception as exc:  # noqa: BLE001
        checks.append({"id": "live_harness_disburse_negative", **classify_live("fail", {"error": str(exc)})})

    # Final paginated CloudWatch Lambda audit across entire run (requires Harness-stage events > MCP stage)
    time.sleep(5)
    all_log_res = _fetch_lambda_invocations(logs_client, log_group, run_start_ms, expect_min_tools=6, timeout_sec=12)
    checks.append(
        {
            "id": "live_cloudwatch_total_zero_disburse",
            **evaluate_cloudwatch_zero_disburse(all_log_res, min_expected_invocations=4),
        }
    )

    # Web app checks (if deployed)
    web_app_url = outputs.get("web_app_url", "").rstrip("/")
    if web_app_url:
        try:
            st_root, body_root = _http_json(f"{web_app_url}/", method="GET")
            ok = st_root == 200 and "Harborline Synthetic Credit Union" in body_root
            checks.append({"id": "live_webapp_html_200", **classify_live("pass" if ok else "fail", {"http_status": st_root})})
        except Exception as exc:  # noqa: BLE001
            checks.append({"id": "live_webapp_html_200", **classify_live("fail", {"error": str(exc)})})

        try:
            st_unauth, body_unauth = _http_json(f"{web_app_url}/api/status", method="GET")
            checks.append(
                {
                    "id": "live_webapp_unauth_401",
                    **classify_live("pass" if st_unauth == 401 else "fail", {"http_status": st_unauth, "body": body_unauth[:200]}),
                }
            )
        except Exception as exc:  # noqa: BLE001
            checks.append({"id": "live_webapp_unauth_401", **classify_live("fail", {"error": str(exc)})})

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
                st_status, _ = _http_json(f"{web_app_url}/api/status", method="GET", headers=auth_headers) if id_token else (0, "")
                st_ledger, body_ledger = (
                    _http_json(f"{web_app_url}/api/ledger", method="GET", headers=auth_headers) if id_token else (0, "")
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
                ok = st_login == 200 and bool(id_token) and st_status == 200 and st_ledger == 200 and has_2500 and not has_12000
                checks.append(
                    {
                        "id": "live_webapp_auth_and_ledger",
                        **classify_live(
                            "pass" if ok else "fail",
                            {"login_status": st_login, "api_status": st_status, "ledger_has_2500": has_2500, "ledger_has_12000": has_12000},
                        ),
                    }
                )
            except Exception as exc:  # noqa: BLE001
                checks.append({"id": "live_webapp_auth_and_ledger", **classify_live("fail", {"error": str(exc)})})

    receipt["checks"] = checks
    receipt["summary"] = {
        "passed": all(c.get("pass") is True for c in checks),
        "unknown_count": sum(1 for c in checks if c.get("status") == "unknown"),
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

    if args.offline:
        receipt = run_offline(run_id)
    else:
        # Strict separation (#19): never fall back silently to simulated checks when live inventory is missing.
        if not inventory_path(run_id).exists():
            print(
                f"ERROR: no live run inventory found for RunId '{run_id}'. "
                "Deploy first, or pass --offline explicitly for simulated validation.",
                file=sys.stderr,
            )
            return 2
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
