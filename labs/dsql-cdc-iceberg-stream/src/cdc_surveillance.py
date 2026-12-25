"""Real Aurora DSQL Stream (CDC) + S3 Tables PutRows surveillance consumer & offline simulator."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import boto3

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "cdc_events.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "cdc_events.json"


def evaluate_cdc_record(rec: dict[str, Any]) -> dict[str, Any]:
    """Validate CDC envelope integrity and flag self-dealing wash trades before Iceberg ingestion."""
    op = str(rec.get("op") or "").upper()
    acct = str(rec.get("account_hash") or "").strip()
    cp = str(rec.get("counterparty_hash") or "").strip()
    notional = float(rec.get("notional_usd", 0.0))

    if op not in {"INSERT", "UPDATE", "DELETE"} or not acct or notional <= 0:
        return {
            "event_id": rec.get("event_id", "UNKNOWN"),
            "action": "QUARANTINED_MALFORMED_CDC",
            "ingested_to_iceberg": False,
            "wash_trade_flagged": False,
        }
    wash = acct == cp
    return {
        "event_id": rec["event_id"],
        "action": "FLAGGED_WASH_TRADE_AND_AUDITED" if wash else "INGESTED_CLEAN",
        "ingested_to_iceberg": True,
        "wash_trade_flagged": wash,
        "iceberg_row": {
            "event_id": rec["event_id"],
            "account_hash": acct,
            "symbol": str(rec.get("symbol", "")),
            "side": str(rec.get("side", "")),
            "notional_usd": notional,
            "wash_trade_flagged": wash,
        },
    }


def process_cdc_batch_offline(records: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    batch = records if records is not None else json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    results = [evaluate_cdc_record(r) for r in batch]
    return {
        "mode": "offline_dsql_cdc_iceberg",
        "total_events": len(results),
        "iceberg_putrows_accepted": sum(1 for r in results if r["ingested_to_iceberg"]),
        "wash_trades_flagged": sum(1 for r in results if r["wash_trade_flagged"]),
        "quarantined_count": sum(1 for r in results if not r["ingested_to_iceberg"]),
        "results": results,
    }


def run_live_validation(
    *,
    cluster_id: str,
    stream_id: str,
    table_bucket_arn: str,
    dsql_client: Any,
    s3tables_client: Any,
) -> list[dict[str, Any]]:
    """Wire-exact live validation against Aurora DSQL GetStream + S3 Tables PutRows."""
    stream_info = dsql_client.get_stream(clusterIdentifier=cluster_id, streamIdentifier=stream_id)
    tbl = s3tables_client.get_table(
        tableBucketARN=table_bucket_arn,
        namespace="trade_surveillance",
        name="cdc_trade_events",
    )
    row = {
        "event_id": "CDC-LIVE-001",
        "account_hash": "acct_alpha_01",
        "symbol": "SYNTH",
        "side": "BUY",
        "notional_usd": 12500.0,
        "wash_trade_flagged": False,
    }
    put = s3tables_client.put_rows(
        tableARN=tbl["tableARN"],
        payloadFormat="JSON",
        payload=json.dumps(row).encode("utf-8"),
    )
    return [
        {
            "id": "live_dsql_cdc_stream_active",
            "pass": stream_info.get("status") == "ACTIVE" and stream_info.get("format") == "JSON",
            "detail": {"status": stream_info.get("status")},
        },
        {
            "id": "live_s3tables_putrows_cdc_ingested",
            "pass": bool(tbl.get("tableARN")) and int(put.get("acceptedRows", 0)) == 1,
            "detail": {"acceptedRows": put.get("acceptedRows", 0)},
        },
    ]


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    is_offline = bool(event.get("force_offline")) or str(event.get("mode", "")).lower() == "offline"
    bucket_arn = os.environ.get("TABLE_BUCKET_ARN", "").strip()
    table_arn = os.environ.get("TABLE_ARN", "").strip()
    if table_arn and not is_offline:
        region = os.environ.get("AWS_REGION", "us-west-2")
        s3t = boto3.client("s3tables", region_name=region)
        records = event.get("records") or json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        evaluated = [evaluate_cdc_record(r) for r in records]
        rows = [e["iceberg_row"] for e in evaluated if e["ingested_to_iceberg"]]
        if rows:
            s3t.put_rows(
                tableARN=table_arn,
                payloadFormat="JSON",
                payload="\n".join(json.dumps(r) for r in rows).encode("utf-8"),
            )
        return {"mode": "live_dsql_cdc_iceberg", "accepted": len(rows), "bucket_arn": bucket_arn}
    return process_cdc_batch_offline(event.get("records"))
