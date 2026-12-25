"""Real Amazon S3 Tables + Athena WorkGroup cutoff client with offline Iceberg pruning simulator."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "coldchain.json"
MIN_ATHENA_BILLED_BYTES = 10 * 1024 * 1024  # 10 MB minimum per Athena query


def execute_athena_query_live(
    sql: str,
    *,
    workgroup: str,
    database: str,
    athena_client: Any,
    catalog: str | None = None,
    client_request_token: str | None = None,
    poll_interval_sec: float = 0.0,
    max_polls: int = 30,
) -> dict[str, Any]:
    """Run an Athena query under WorkGroup cutoff and return terminal state + bytes scanned."""
    ctx: dict[str, str] = {"Database": database}
    if catalog:
        ctx["Catalog"] = catalog
    kwargs: dict[str, Any] = {
        "QueryString": sql,
        "WorkGroup": workgroup,
        "QueryExecutionContext": ctx,
    }
    if client_request_token:
        kwargs["ClientRequestToken"] = client_request_token
    start = athena_client.start_query_execution(**kwargs)
    qid = start["QueryExecutionId"]

    for _ in range(max_polls):
        desc = athena_client.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        state = desc["Status"]["State"]
        if state in ("SUCCEEDED", "FAILED", "CANCELLED"):
            stats = desc.get("Statistics") or {}
            reason = desc["Status"].get("StateChangeReason", "")
            rows = []
            if state == "SUCCEEDED":
                res = athena_client.get_query_results(QueryExecutionId=qid)
                rows = res.get("ResultSet", {}).get("Rows", [])
            return {
                "query_execution_id": qid,
                "state": state,
                "reason": reason,
                "data_scanned_in_bytes": int(stats.get("DataScannedInBytes", 0)),
                "row_count": len(rows),
            }
        if poll_interval_sec > 0:
            time.sleep(poll_interval_sec)
    return {"query_execution_id": qid, "state": "TIMEOUT", "data_scanned_in_bytes": 0}


def run_live_validation(
    *,
    table_bucket_arn: str,
    workgroup_name: str,
    s3tables_client: Any,
    athena_client: Any,
) -> list[dict[str, Any]]:
    """Wire-exact live validation verifying S3 Tables Iceberg metadata + Athena cutoff enforcement."""
    tbl = s3tables_client.get_table(
        tableBucketARN=table_bucket_arn,
        namespace="coldchain_telemetry",
        name="container_readings",
    )
    pruned = execute_athena_query_live(
        "SELECT corridor_id, container_id, MAX(temp_c) FROM container_readings "
        "WHERE shipment_date='2026-12-20' AND corridor_id='NRT-SEA' GROUP BY 1,2",
        workgroup=workgroup_name,
        database="coldchain_telemetry",
        athena_client=athena_client,
    )
    full_scan = execute_athena_query_live(
        "SELECT * FROM container_readings",
        workgroup=workgroup_name,
        database="coldchain_telemetry",
        athena_client=athena_client,
    )
    return [
        {"id": "live_s3tables_iceberg_table_exists", "pass": tbl.get("name") == "container_readings" and bool(tbl.get("tableARN")), "detail": {"tableARN": tbl.get("tableARN")}},
        {"id": "live_athena_pruned_query_succeeds", "pass": pruned["state"] == "SUCCEEDED", "detail": pruned},
        {"id": "live_athena_unpruned_scan_blocked_by_cutoff", "pass": full_scan["state"] in ("FAILED", "CANCELLED") and "cutoff" in full_scan.get("reason", "").lower(), "detail": full_scan},
    ]


def simulate_query(
    *,
    shipment_date: str | None = None,
    corridor_id: str | None = None,
    cutoff_bytes: int | None = None,
) -> dict[str, Any]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    limit = cutoff_bytes if cutoff_bytes is not None else int(data["workgroup_cutoff_bytes"])
    partitions = data["partitions"]

    scanned_parts = [
        p
        for p in partitions
        if (shipment_date is None or p["shipment_date"] == shipment_date)
        and (corridor_id is None or p["corridor_id"] == corridor_id)
    ]
    bytes_scanned = sum(int(p["parquet_bytes"]) for p in scanned_parts)
    if bytes_scanned > limit:
        return {
            "status": "CANCELLED_BY_WORKGROUP_CUTOFF",
            "bytes_scanned": bytes_scanned,
            "cutoff_bytes": limit,
            "partitions_scanned": len(scanned_parts),
            "estimated_cost_usd": 0.0,
            "error": f"Query exceeded BytesScannedCutoffPerQuery ({bytes_scanned} > {limit})",
        }

    billed_bytes = max(bytes_scanned, MIN_ATHENA_BILLED_BYTES) if bytes_scanned > 0 else 0
    cost_usd = round((billed_bytes / (1024**4)) * float(data["athena_price_per_tb_usd"]), 8)
    matches = [
        r
        for r in data["sample_excursions"]
        if (shipment_date is None or r["shipment_date"] == shipment_date)
        and (corridor_id is None or r["corridor_id"] == corridor_id)
    ]
    return {
        "status": "SUCCEEDED",
        "bytes_scanned": bytes_scanned,
        "cutoff_bytes": limit,
        "partitions_scanned": len(scanned_parts),
        "total_partitions": len(partitions),
        "estimated_cost_usd": cost_usd,
        "excursions": matches,
    }
