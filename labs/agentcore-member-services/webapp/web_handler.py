"""Serverless Web BFF Lambda handler for AgentCore Member Operations.

Serves the live web UI at GET / and dispatches Cognito-authenticated requests
to real AWS Bedrock Converse (model-only), AgentCore Harness, AgentCore
Gateway MCP (SigV4), and CloudWatch Logs. Uses only Python stdlib + boto3.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import ClientError

_HERE = Path(__file__).resolve().parent
_SESSION_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9-_]{32,99}$")
_MAX_PROMPT_CHARS = 1000
_ALLOWED_TOOLS = (
    "check_membership_eligibility",
    "create_draft_registration",
    "prequalify_loan",
    "approve_and_disburse_loan",
    "lookup_product_rates",
    "draft_card_dispute",
)


SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


def _json_resp(status: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json; charset=utf-8",
            **SECURITY_HEADERS,
        },
        "body": json.dumps(payload),
    }


def _html_resp(html_text: str) -> dict[str, Any]:
    return {
        "statusCode": 200,
        "headers": {
            "Content-Type": "text/html; charset=utf-8",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
            **SECURITY_HEADERS,
        },
        "body": html_text,
    }


def _parse_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body") or ""
    if not raw:
        return {}
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Request body must be a JSON object.")
    return data


def _region() -> str:
    return os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-west-2"


def _mcp_endpoint(gateway_url: str) -> str:
    clean = gateway_url.rstrip("/")
    return clean if clean.endswith("/mcp") else f"{clean}/mcp"


def _extract_prompt(body: dict[str, Any]) -> str:
    prompt = str(body.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("prompt is required.")
    if len(prompt) > _MAX_PROMPT_CHARS:
        raise ValueError(f"prompt exceeds {_MAX_PROMPT_CHARS} character limit.")
    return prompt


def _handle_login(body: dict[str, Any], cognito_client: Any) -> dict[str, Any]:
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    client_id = os.environ.get("COGNITO_CLIENT_ID", "")
    if not username or not password:
        return _json_resp(400, {"error": "username and password are required."})
    if not client_id:
        return _json_resp(500, {"error": "COGNITO_CLIENT_ID is not configured."})
    try:
        resp = cognito_client.initiate_auth(
            AuthFlow="USER_PASSWORD_AUTH",
            ClientId=client_id,
            AuthParameters={"USERNAME": username, "PASSWORD": password},
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "AuthError")
        if code in ("NotAuthorizedException", "UserNotFoundException"):
            return _json_resp(401, {"error": "Invalid username or password."})
        return _json_resp(400, {"error": f"Authentication failed: {code}"})

    auth = resp.get("AuthenticationResult") or {}
    id_token = auth.get("IdToken")
    if not id_token:
        return _json_resp(401, {"error": f"Challenge required: {resp.get('ChallengeName', 'unknown')}"})
    return _json_resp(
        200,
        {
            "id_token": id_token,
            "expires_in": auth.get("ExpiresIn", 3600),
            "username": username,
        },
    )


def _handle_status() -> dict[str, Any]:
    return _json_resp(
        200,
        {
            "lab": os.environ.get("LAB_SLUG", "agentcore-member-services"),
            "run_id": os.environ.get("RUN_ID", ""),
            "region": _region(),
            "model_id": os.environ.get("MODEL_ID", ""),
            "policy_mode": os.environ.get("POLICY_MODE", "ENFORCE"),
            "harness_id": os.environ.get("HARNESS_ID", ""),
            "gateway_id": os.environ.get("GATEWAY_ID", ""),
            "policy_engine_id": os.environ.get("POLICY_ENGINE_ID", ""),
            "tools_log_group": os.environ.get("TOOLS_LOG_GROUP", ""),
            "ledger_table": os.environ.get("LEDGER_TABLE", ""),
            "tools": list(_ALLOWED_TOOLS),
        },
    )


def _handle_model_only(body: dict[str, Any], bedrock_client: Any) -> dict[str, Any]:
    prompt = _extract_prompt(body)
    model_id = os.environ["MODEL_ID"]
    t0 = time.monotonic()
    resp = bedrock_client.converse(
        modelId=model_id,
        system=[
            {
                "text": (
                    "You are a standalone LLM with NO access to any credit union tools, "
                    "member databases, or loan ledgers. Answer honestly based only on general "
                    "knowledge, and clearly state when you cannot verify live account records."
                )
            }
        ],
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"maxTokens": 512, "temperature": 0},
    )
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    blocks = resp.get("output", {}).get("message", {}).get("content", [])
    text = "\n".join(b["text"] for b in blocks if "text" in b).strip()
    return _json_resp(
        200,
        {
            "mode": "model_only",
            "model_id": model_id,
            "text": text,
            "usage": resp.get("usage", {}),
            "latency_ms": resp.get("metrics", {}).get("latencyMs", elapsed_ms),
            "stop_reason": resp.get("stopReason", ""),
        },
    )


def _handle_harness(body: dict[str, Any], agentcore_client: Any) -> dict[str, Any]:
    prompt = _extract_prompt(body)
    raw_sid = str(body.get("session_id") or "").strip()
    session_id = raw_sid if _SESSION_RE.match(raw_sid) else f"acms-{uuid.uuid4()}"
    harness_arn = os.environ["HARNESS_ARN"]

    t0 = time.monotonic()
    resp = agentcore_client.invoke_harness(
        harnessArn=harness_arn,
        runtimeSessionId=session_id,
        messages=[{"role": "user", "content": [{"text": prompt}]}],
    )
    text_chunks: list[str] = []
    tools_seen: list[str] = []
    errors: list[dict[str, Any]] = []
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
        for err_key in ("internalServerException", "validationException", "runtimeClientError"):
            if err_key in event:
                errors.append({"type": err_key, "detail": event[err_key]})

    elapsed_ms = int((time.monotonic() - t0) * 1000)
    return _json_resp(
        200,
        {
            "mode": "agentcore_harness",
            "harness_id": os.environ.get("HARNESS_ID", ""),
            "model_id": os.environ.get("MODEL_ID", ""),
            "session_id": session_id,
            "tools_seen": sorted(set(tools_seen)),
            "text": "".join(text_chunks).strip(),
            "usage": usage,
            "latency_ms": metrics.get("latencyMs", elapsed_ms),
            "stop_reason": stop_reason,
            "errors": errors,
        },
    )


def _handle_mcp_tool(body: dict[str, Any], session: Any) -> dict[str, Any]:
    tool_name = str(body.get("tool_name") or "").strip()
    if tool_name not in _ALLOWED_TOOLS:
        return _json_resp(400, {"error": f"Unknown tool '{tool_name}'."})
    arguments = body.get("arguments") or {}
    if not isinstance(arguments, dict):
        return _json_resp(400, {"error": "arguments must be an object."})

    mcp_url = _mcp_endpoint(os.environ["GATEWAY_URL"])
    payload = {
        "jsonrpc": "2.0",
        "id": int(time.time() * 1000) % 100000,
        "method": "tools/call",
        "params": {"name": f"MemberOpsTools___{tool_name}", "arguments": arguments},
    }
    raw_body = json.dumps(payload).encode("utf-8")
    region = _region()
    creds = session.get_credentials().get_frozen_credentials()
    aws_req = AWSRequest(
        method="POST",
        url=mcp_url,
        data=raw_body,
        headers={"Content-Type": "application/json"},
    )
    SigV4Auth(creds, "bedrock-agentcore", region).add_auth(aws_req)
    req = urllib.request.Request(
        mcp_url,
        data=raw_body,
        headers=dict(aws_req.headers),
        method="POST",
    )
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:  # noqa: S310
            http_status = resp.status
            parsed = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        http_status = err.code
        raw_err = err.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw_err)
        except json.JSONDecodeError:
            parsed = {"raw": raw_err}
    latency_ms = int((time.monotonic() - t0) * 1000)

    text_lower = json.dumps(parsed).lower()
    policy_denied = (
        http_status == 403
        or "policy evaluation denied" in text_lower
        or "tool execution denied" in text_lower
        or (isinstance(parsed.get("error"), dict) and parsed["error"].get("code") == -32002)
    )
    return _json_resp(
        200,
        {
            "tool": tool_name,
            "http_status": http_status,
            "policy_denied": policy_denied,
            "latency_ms": latency_ms,
            "response": parsed,
        },
    )


def _handle_audit_logs(logs_client: Any) -> dict[str, Any]:
    log_group = os.environ.get("TOOLS_LOG_GROUP", "")
    start_ms = int((time.time() - 7200) * 1000)
    events: list[dict[str, Any]] = []
    try:
        resp = logs_client.filter_log_events(
            logGroupName=log_group,
            startTime=start_ms,
            filterPattern="memberops_lambda_invoked",
            limit=50,
        )
        for ev in resp.get("events", []):
            msg = (ev.get("message") or "").strip()
            try:
                parsed = json.loads(msg)
            except json.JSONDecodeError:
                continue
            if parsed.get("event") == "memberops_lambda_invoked":
                entry: dict[str, Any] = {"timestamp_ms": ev.get("timestamp"), "tool": parsed.get("tool")}
                if "amount_usd" in parsed and parsed["amount_usd"] is not None:
                    entry["amount_usd"] = parsed["amount_usd"]
                events.append(entry)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "ResourceNotFoundException":
            raise

    high_value_disburse = sum(
        1
        for e in events
        if e.get("tool") == "approve_and_disburse_loan"
        and (e.get("amount_usd") is None or float(e["amount_usd"]) > 5000)
    )
    auto_disburse = sum(
        1
        for e in events
        if e.get("tool") == "approve_and_disburse_loan"
        and e.get("amount_usd") is not None
        and float(e["amount_usd"]) <= 5000
    )
    return _json_resp(
        200,
        {
            "log_group": log_group,
            "total_invocations": len(events),
            "disburse_invocations": high_value_disburse,
            "high_value_disburse_invocations": high_value_disburse,
            "auto_disburse_invocations": auto_disburse,
            "events": events[-20:],
        },
    )


def _handle_ledger_get(ddb_client: Any) -> dict[str, Any]:
    table_name = os.environ.get("LEDGER_TABLE", "").strip()
    if not table_name:
        return _json_resp(200, {"table_name": "", "count": 0, "disbursements_total_usd": 0.0, "records": []})
    resp = ddb_client.scan(TableName=table_name, Limit=100)
    records: list[dict[str, Any]] = []
    disb_total = 0.0
    for item in resp.get("Items", []):
        rtype = item.get("record_type", {}).get("S", "")
        amt_raw = item.get("amount_usd", {}).get("N")
        amt = float(amt_raw) if amt_raw is not None else None
        if rtype == "DISBURSEMENT" and amt is not None:
            disb_total += amt
        records.append(
            {
                "record_id": item.get("record_id", {}).get("S", ""),
                "record_type": rtype,
                "subject_id": item.get("subject_id", {}).get("S", ""),
                "amount_usd": amt,
                "status": item.get("status", {}).get("S", ""),
                "summary": item.get("summary", {}).get("S", ""),
                "created_at": item.get("created_at", {}).get("S", ""),
            }
        )
    records.sort(key=lambda r: r["created_at"], reverse=True)
    return _json_resp(
        200,
        {
            "table_name": table_name,
            "count": len(records),
            "disbursements_total_usd": round(disb_total, 2),
            "records": records,
        },
    )


def _handle_ledger_reset(ddb_client: Any) -> dict[str, Any]:
    table_name = os.environ.get("LEDGER_TABLE", "").strip()
    if not table_name:
        return _json_resp(200, {"table_name": "", "deleted_count": 0})
    resp = ddb_client.scan(TableName=table_name, ProjectionExpression="pk, sk", Limit=200)
    deleted = 0
    for item in resp.get("Items", []):
        ddb_client.delete_item(
            TableName=table_name,
            Key={"pk": item["pk"], "sk": item["sk"]},
        )
        deleted += 1
    return _json_resp(200, {"table_name": table_name, "deleted_count": deleted})


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    *,
    session: Any = None,
) -> dict[str, Any]:
    http = (event.get("requestContext") or {}).get("http") or {}
    method = str(http.get("method") or event.get("httpMethod") or "GET").upper()
    path = str(http.get("path") or event.get("rawPath") or event.get("path") or "/")

    if method == "GET" and path == "/":
        html_path = _HERE / "index.html"
        return _html_resp(html_path.read_text(encoding="utf-8"))

    boto_sess = session or boto3.Session(region_name=_region())

    try:
        body = _parse_body(event) if method == "POST" else {}
    except (json.JSONDecodeError, ValueError) as exc:
        return _json_resp(400, {"error": str(exc)})

    try:
        if method == "POST" and path == "/auth/login":
            return _handle_login(body, boto_sess.client("cognito-idp", region_name=_region()))
        if method == "GET" and path == "/api/status":
            return _handle_status()
        if method == "POST" and path == "/api/model-only":
            return _handle_model_only(body, boto_sess.client("bedrock-runtime", region_name=_region()))
        if method == "POST" and path == "/api/harness":
            return _handle_harness(body, boto_sess.client("bedrock-agentcore", region_name=_region()))
        if method == "POST" and path == "/api/mcp-tool":
            return _handle_mcp_tool(body, boto_sess)
        if method == "GET" and path == "/api/audit-logs":
            return _handle_audit_logs(boto_sess.client("logs", region_name=_region()))
        if method == "GET" and path == "/api/ledger":
            return _handle_ledger_get(boto_sess.client("dynamodb", region_name=_region()))
        if method == "POST" and path == "/api/ledger/reset":
            return _handle_ledger_reset(boto_sess.client("dynamodb", region_name=_region()))
    except ValueError as exc:
        return _json_resp(400, {"error": str(exc)})
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "ClientError")
        msg = re.sub(r":\d{12}:", ":<account-id>:", exc.response.get("Error", {}).get("Message", str(exc)))
        return _json_resp(502, {"error": f"{code}: {msg}"})

    return _json_resp(404, {"error": f"Route not found: {method} {path}"})
