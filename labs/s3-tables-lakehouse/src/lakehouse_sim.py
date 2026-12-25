"""Offline Apache Iceberg partition-pruning & Athena WorkGroup cutoff economics simulator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "coldchain.json"
MIN_ATHENA_BILLED_BYTES = 10 * 1024 * 1024  # 10 MB minimum per Athena query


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
