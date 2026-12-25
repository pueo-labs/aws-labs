"""Confidence-gated Bedrock Data Automation extraction router."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "bda_extractions.json"
REQUIRED_FIELDS = ("claim_id", "asset_serial", "estimated_repair_usd", "hazard_detected")
MIN_CONFIDENCE = 0.85
AUTO_APPROVE_MAX_USD = 5000.0


def route_bda_extraction(extraction: dict[str, Any]) -> dict[str, Any]:
    fields = extraction.get("fields") or {}
    missing = [k for k in REQUIRED_FIELDS if k not in fields]
    if missing:
        return {"route": "REJECTED_SCHEMA_INCOMPLETE", "missing_fields": missing}

    min_conf = min(float(fields[k].get("confidence", 0.0)) for k in REQUIRED_FIELDS)
    if bool(fields["hazard_detected"].get("value")):
        return {"route": "SAFETY_ESCALATION", "min_confidence": min_conf}
    if min_conf < MIN_CONFIDENCE:
        return {"route": "HUMAN_REVIEW_LOW_CONFIDENCE", "min_confidence": min_conf}
    if float(fields["estimated_repair_usd"]["value"]) > AUTO_APPROVE_MAX_USD:
        return {"route": "SENIOR_ADJUSTER_REVIEW", "min_confidence": min_conf}
    return {"route": "AUTO_APPROVE_QUEUE", "min_confidence": min_conf}


def run_fixture_suite() -> list[dict[str, Any]]:
    items = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    checks = []
    for item in items:
        res = route_bda_extraction(item)
        checks.append(
            {
                "id": f"route_{item['claim_id']}",
                "pass": res["route"] == item["expected_route"],
                "expected": item["expected_route"],
                "actual": res["route"],
            }
        )
    # Negative control: malformed payload missing required schema field
    bad = route_bda_extraction({"fields": {"claim_id": {"value": "CLM-BAD", "confidence": 0.99}}})
    checks.append(
        {
            "id": "negative_malformed_blueprint_rejected",
            "pass": bad["route"] == "REJECTED_SCHEMA_INCOMPLETE",
            "actual": bad,
        }
    )
    return checks


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    return route_bda_extraction(event)
