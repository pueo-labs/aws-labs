"""Real Amazon DataZone V2 / SageMaker Unified Studio governance simulator & Stubber validator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "subscriptions.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "subscriptions.json"


def evaluate_data_access_request(req: dict[str, Any]) -> dict[str, Any]:
    approved = bool(req.get("subscription_approved", False))
    glossary_ok = bool(req.get("glossary_terms_attached", False))
    tier = str(req.get("classification_tier") or "")

    if tier == "restricted_raw_pii":
        return {
            "request_id": req.get("request_id", "AD_HOC"),
            "status": "DENIED_RESTRICTED_PII_POLICY",
            "grant_issued": False,
            "reason": "Raw restricted PII tables cannot be subscribed by AI copilot projects.",
        }
    if not approved:
        return {
            "request_id": req.get("request_id", "AD_HOC"),
            "status": "DENIED_SUBSCRIPTION_NOT_APPROVED",
            "grant_issued": False,
            "reason": "DataZone subscription approval required before Lake Formation / Glue grant.",
        }
    if not glossary_ok:
        return {
            "request_id": req.get("request_id", "AD_HOC"),
            "status": "DENIED_MISSING_GLOSSARY_METADATA",
            "grant_issued": False,
            "reason": "Business glossary metadata terms are mandatory for governed AI consumption.",
        }
    return {
        "request_id": req["request_id"],
        "status": "GRANTED_SUBSCRIPTION_ACCESS",
        "grant_issued": True,
        "asset_name": req["asset_name"],
    }


def run_live_validation(
    *,
    domain_id: str,
    project_id: str,
    datazone_client: Any,
) -> list[dict[str, Any]]:
    """Wire-exact live validation against Amazon DataZone GetDomain + GetProject."""
    dom = datazone_client.get_domain(identifier=domain_id)
    proj = datazone_client.get_project(domainIdentifier=domain_id, identifier=project_id)
    return [
        {
            "id": "live_datazone_v2_domain_available",
            "pass": dom.get("status") == "AVAILABLE" and dom.get("domainVersion") == "V2",
            "detail": {"status": dom.get("status"), "version": dom.get("domainVersion")},
        },
        {
            "id": "live_datazone_consumer_project_active",
            "pass": proj.get("projectStatus") == "ACTIVE" and proj.get("id") == project_id,
        },
    ]


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    if "asset_name" in event:
        return {"mode": "offline_datazone_governance", **evaluate_data_access_request(event)}
    reqs = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    results = [evaluate_data_access_request(r) for r in reqs]
    return {
        "mode": "offline_datazone_governance",
        "total_requests": len(results),
        "granted_count": sum(1 for r in results if r["grant_issued"]),
        "denied_count": sum(1 for r in results if not r["grant_issued"]),
        "results": results,
    }
