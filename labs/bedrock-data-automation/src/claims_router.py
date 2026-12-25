"""Real Bedrock Data Automation + DynamoDB claims router with offline fixture validator."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import boto3

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "bda_extractions.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "bda_extractions.json"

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


def start_and_poll_bda(
    *,
    s3_input_uri: str,
    s3_output_uri: str,
    project_arn: str,
    profile_arn: str,
    bda_client: Any,
    poll_interval_sec: float = 0.0,
    max_polls: int = 20,
) -> dict[str, Any]:
    """Invoke real bedrock-data-automation-runtime InvokeDataAutomationAsync and poll status."""
    started = bda_client.invoke_data_automation_async(
        inputConfiguration={"s3Uri": s3_input_uri},
        outputConfiguration={"s3Uri": s3_output_uri},
        dataAutomationConfiguration={"dataAutomationProjectArn": project_arn, "stage": "DEVELOPMENT"},
        dataAutomationProfileArn=profile_arn,
    )
    inv_arn = started["invocationArn"]
    for _ in range(max_polls):
        status_resp = bda_client.get_data_automation_status(invocationArn=inv_arn)
        st = status_resp.get("status", "")
        if st in ("Success", "ClientError", "ServiceError"):
            return {
                "invocation_arn": inv_arn,
                "status": st,
                "output_uri": (status_resp.get("outputConfiguration") or {}).get("s3Uri", ""),
                "error_message": status_resp.get("errorMessage", ""),
            }
        if poll_interval_sec > 0:
            time.sleep(poll_interval_sec)
    return {"invocation_arn": inv_arn, "status": "TIMEOUT"}


def persist_claim_decision(
    claim_id: str,
    decision: dict[str, Any],
    *,
    table_name: str,
    dynamodb_client: Any,
) -> dict[str, Any]:
    """Persist routed claim decision to Amazon DynamoDB (On-Demand PAY_PER_REQUEST)."""
    item = {
        "claim_id": {"S": claim_id},
        "route": {"S": decision["route"]},
        "min_confidence": {"N": str(round(float(decision.get("min_confidence", 0.0)), 4))},
    }
    dynamodb_client.put_item(TableName=table_name, Item=item)
    readback = dynamodb_client.get_item(TableName=table_name, Key={"claim_id": {"S": claim_id}}).get("Item", {})
    return {"claim_id": claim_id, "persisted_route": (readback.get("route") or {}).get("S", "")}


def run_live_validation(
    *,
    bucket_name: str,
    project_arn: str,
    profile_arn: str,
    table_name: str,
    bda_client: Any,
    dynamodb_client: Any,
) -> list[dict[str, Any]]:
    bda_res = start_and_poll_bda(
        s3_input_uri=f"s3://{bucket_name}/inputs/sample_claim.pdf",
        s3_output_uri=f"s3://{bucket_name}/outputs/",
        project_arn=project_arn,
        profile_arn=profile_arn,
        bda_client=bda_client,
    )
    items = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    routed_ok = route_bda_extraction(items[0])
    routed_haz = route_bda_extraction(items[2])
    persisted_ok = persist_claim_decision(items[0]["claim_id"], routed_ok, table_name=table_name, dynamodb_client=dynamodb_client)
    persisted_haz = persist_claim_decision(items[2]["claim_id"], routed_haz, table_name=table_name, dynamodb_client=dynamodb_client)
    return [
        {"id": "live_bda_async_job_succeeded", "pass": bda_res["status"] == "Success", "detail": bda_res},
        {"id": "live_dynamodb_persisted_auto_and_safety_routes", "pass": persisted_ok["persisted_route"] == "AUTO_APPROVE_QUEUE" and persisted_haz["persisted_route"] == "SAFETY_ESCALATION"},
    ]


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
    decision = route_bda_extraction(event)
    table_name = os.environ.get("CLAIMS_TABLE", "").strip()
    claim_id = str((event.get("fields") or {}).get("claim_id", {}).get("value") or event.get("claim_id") or "")
    if table_name and claim_id and not event.get("force_offline"):
        ddb = boto3.client("dynamodb", region_name=os.environ.get("AWS_REGION", "us-west-2"))
        persisted = persist_claim_decision(claim_id, decision, table_name=table_name, dynamodb_client=ddb)
        return {**decision, "persisted": persisted}
    return decision
