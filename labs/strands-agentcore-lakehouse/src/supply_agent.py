"""Atlas Synthetic Manufacturing - Strands-style Agent on AgentCore Runtime + S3 Tables PutRows.

Dual-mode engine:
- offline mode ($0 AWS spend): evaluates the Cedar warehouse/quantity policy boundary
  and simulates S3 Tables PutRows streaming ingestion.
- aws mode: executes real botocore 1.45.8 calls:
  * s3tables:PutRows (JSON streaming ingestion into Apache Iceberg)
  * bedrock-agentcore:InvokeAgentRuntime (>= 33-char runtimeSessionId)
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

MAX_APPROVED_QTY = 500


def load_scenarios() -> list[dict[str, Any]]:
    candidates = [
        Path(__file__).resolve().parent.parent / "fixtures" / "reorder_scenarios.json",
        Path(__file__).resolve().parent / "fixtures" / "reorder_scenarios.json",
    ]
    for fp in candidates:
        if fp.exists():
            return json.loads(fp.read_text(encoding="utf-8"))
    return []


def evaluate_cedar_reorder_policy(warehouse_zone: str, quantity: Any) -> dict[str, Any]:
    """Mirror of the Cedar Gateway Policy (PermitReorder / ForbidReorder)."""
    if warehouse_zone != "approved_zone":
        return {
            "decision": "DENY",
            "error_code": -32002,
            "policy": "ForbidReorder",
            "reason": f"warehouse_zone '{warehouse_zone}' is not 'approved_zone'.",
        }
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1 or quantity > MAX_APPROVED_QTY:
        return {
            "decision": "DENY",
            "error_code": -32002,
            "policy": "ForbidReorder",
            "reason": f"quantity {quantity!r} violates Cedar bounds [1..{MAX_APPROVED_QTY}].",
        }
    return {
        "decision": "ALLOW",
        "error_code": 0,
        "policy": "PermitReorder",
        "reason": "Authorized for direct S3 Tables PutRows ingestion.",
    }


def stream_rows_to_s3_tables(
    *,
    table_arn: str,
    rows: list[dict[str, Any]],
    region: str = "us-west-2",
    s3tables_client: Any = None,
) -> dict[str, Any]:
    """Real boto3 s3tables:PutRows call (Dec 2026 direct Iceberg streaming)."""
    import boto3

    client = s3tables_client or boto3.client("s3tables", region_name=region)
    ndjson = ("\n".join(json.dumps(r) for r in rows)).encode("utf-8")
    resp = client.put_rows(
        tableARN=table_arn,
        payload=ndjson,
        payloadFormat="JSON",
    )
    return {
        "operation": "s3tables:PutRows",
        "table_arn": table_arn,
        "rows_sent": len(rows),
        "accepted_rows": resp.get("acceptedRows", 0),
    }


def invoke_strands_runtime(
    *,
    agent_runtime_arn: str,
    prompt_payload: dict[str, Any],
    region: str = "us-west-2",
    agentcore_client: Any = None,
) -> dict[str, Any]:
    """Real boto3 bedrock-agentcore:InvokeAgentRuntime call (>= 33-char session ID)."""
    import boto3

    client = agentcore_client or boto3.client("bedrock-agentcore", region_name=region)
    session_id = f"atlas-strands-sess-{uuid.uuid4()}"
    resp = client.invoke_agent_runtime(
        agentRuntimeArn=agent_runtime_arn,
        runtimeSessionId=session_id,
        contentType="application/json",
        accept="application/json",
        payload=json.dumps(prompt_payload).encode("utf-8"),
    )
    raw = resp.get("response")
    body = raw.read().decode("utf-8") if hasattr(raw, "read") else (raw.decode("utf-8") if isinstance(raw, bytes) else str(raw))
    return {
        "operation": "bedrock-agentcore:InvokeAgentRuntime",
        "runtime_session_id": resp.get("runtimeSessionId", session_id),
        "status_code": resp.get("statusCode", 200),
        "response_body": json.loads(body) if body.strip().startswith("{") else body,
    }


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    force_offline = bool(event.get("force_offline"))
    mode = "offline" if force_offline else str(event.get("mode") or os.environ.get("EXECUTION_MODE", "offline"))
    sku = str(event.get("sku") or "SERVO-AX9-TITANIUM")
    warehouse_zone = str(event.get("warehouse_zone") or "approved_zone")
    raw_qty = event.get("quantity", 120)
    if isinstance(raw_qty, bool):
        quantity: Any = raw_qty
    else:
        try:
            quantity = int(raw_qty)
        except (ValueError, TypeError):
            quantity = raw_qty
    event_id = str(event.get("event_id") or f"REORD-{uuid.uuid4().hex[:8].upper()}")

    auth = evaluate_cedar_reorder_policy(warehouse_zone, quantity)
    if auth["decision"] != "ALLOW":
        return {
            "mode": mode,
            "lab": "strands-agentcore-lakehouse",
            "authorization": auth,
            "s3_tables_putrows": {"executed": False, "accepted_rows": 0},
        }

    row = {"event_id": event_id, "sku": sku, "warehouse_zone": warehouse_zone, "quantity": quantity}
    if mode == "aws":
        table_arn = str(event.get("table_arn") or os.environ["REORDER_TABLE_ARN"])
        put_res = stream_rows_to_s3_tables(
            table_arn=table_arn,
            rows=[row],
            region=str(event.get("region") or os.environ.get("AWS_REGION", "us-west-2")),
        )
        return {
            "mode": "aws",
            "lab": "strands-agentcore-lakehouse",
            "authorization": auth,
            "s3_tables_putrows": {"executed": True, **put_res},
        }

    return {
        "mode": "offline",
        "lab": "strands-agentcore-lakehouse",
        "authorization": auth,
        "s3_tables_putrows": {
            "executed": True,
            "operation": "s3tables:PutRows (simulated)",
            "payloadFormat": "JSON",
            "accepted_rows": 1,
            "row": row,
        },
    }
