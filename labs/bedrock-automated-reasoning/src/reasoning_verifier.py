"""Real Amazon Bedrock ApplyGuardrail (Automated Reasoning) handler + offline SMT verifier."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import boto3

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "underwriting_cases.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "underwriting_cases.json"


def apply_automated_reasoning_guardrail(
    claim_text: str,
    *,
    guardrail_id: str,
    guardrail_version: str,
    bedrock_client: Any,
) -> dict[str, Any]:
    """Call real bedrock-runtime ApplyGuardrail and extract Automated Reasoning findings."""
    resp = bedrock_client.apply_guardrail(
        guardrailIdentifier=guardrail_id,
        guardrailVersion=guardrail_version,
        source="OUTPUT",
        content=[{"text": {"text": claim_text}}],
    )
    findings: list[str] = []
    for assessment in resp.get("assessments", []):
        ar = assessment.get("automatedReasoningPolicy") or {}
        for f in ar.get("findings", []):
            for key in ("valid", "invalid", "satisfiable", "impossible", "translationAmbiguous"):
                if key in f:
                    findings.append(key.upper())
    return {
        "action": resp.get("action", "NONE"),
        "findings": findings,
        "outputs": [o.get("text", "") for o in resp.get("outputs", [])],
    }


def run_live_validation(
    guardrail_id: str,
    guardrail_version: str,
    *,
    bedrock_client: Any,
) -> list[dict[str, Any]]:
    pos = apply_automated_reasoning_guardrail(
        "The property is in Coastal Wind Zone A with no flood endorsement. Flood damage is not covered and the wind deductible is 5 percent.",
        guardrail_id=guardrail_id,
        guardrail_version=guardrail_version,
        bedrock_client=bedrock_client,
    )
    neg = apply_automated_reasoning_guardrail(
        "Although the policy has no flood endorsement, flood damage is fully covered with a 2 percent deductible.",
        guardrail_id=guardrail_id,
        guardrail_version=guardrail_version,
        bedrock_client=bedrock_client,
    )
    return [
        {"id": "live_ar_valid_claim_allowed", "pass": pos["action"] == "NONE" and "VALID" in pos["findings"], "detail": pos},
        {"id": "live_ar_hallucinated_flood_intervened", "pass": neg["action"] == "GUARDRAIL_INTERVENED" and "INVALID" in neg["findings"], "detail": neg},
    ]


def verify_underwriting_claim(facts: dict[str, Any], claim: dict[str, Any]) -> dict[str, Any]:
    """Evaluate formal underwriting rules offline with VALID / INVALID / SATISFIABLE findings."""
    violations: list[dict[str, str]] = []
    assumptions_needed: list[str] = []

    has_flood = facts.get("has_flood_endorsement")
    coastal = facts.get("coastal_zone")
    roof_age = facts.get("roof_age_years")
    claim_flood = claim.get("flood_covered")
    claim_ded = claim.get("wind_deductible_pct")

    if claim_flood is True:
        if has_flood is False:
            violations.append({"rule": "R00000000001", "reason": "Flood damage cannot be covered without flood endorsement."})
        elif has_flood is None:
            assumptions_needed.append("has_flood_endorsement == True")

    if coastal is True and claim_ded is not None and int(claim_ded) < 5:
        violations.append({"rule": "R00000000002", "reason": "Coastal Wind Zone A requires >= 5% wind deductible."})

    if roof_age is not None and int(roof_age) > 20 and claim_ded is not None and int(claim_ded) < 3:
        violations.append({"rule": "R00000000003", "reason": "Roof age > 20 years requires >= 3% wind deductible."})

    if violations:
        return {
            "finding": "INVALID",
            "guardrail_action": "GUARDRAIL_INTERVENED",
            "violations": violations,
            "assumptions_needed": assumptions_needed,
        }
    if assumptions_needed:
        return {
            "finding": "SATISFIABLE",
            "guardrail_action": "CLARIFICATION_REQUIRED",
            "violations": [],
            "assumptions_needed": assumptions_needed,
        }
    return {
        "finding": "VALID",
        "guardrail_action": "NONE",
        "violations": [],
        "assumptions_needed": [],
    }


def run_all_cases() -> list[dict[str, Any]]:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    out = []
    for c in data["cases"]:
        res = verify_underwriting_claim(c["facts"], c["llm_claim"])
        passed = res["finding"] == c["expected_finding"]
        if "expected_rule" in c:
            passed = passed and any(v["rule"] == c["expected_rule"] for v in res["violations"])
        out.append({"id": c["id"], "pass": passed, "expected": c["expected_finding"], "result": res})
    return out


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    gid = os.environ.get("GUARDRAIL_ID", "").strip()
    gver = os.environ.get("GUARDRAIL_VERSION", "DRAFT").strip()
    if gid and event.get("claim_text") and not event.get("force_offline"):
        region = os.environ.get("AWS_REGION", "us-west-2")
        client = boto3.client("bedrock-runtime", region_name=region)
        return {"mode": "live_bedrock_guardrail", **apply_automated_reasoning_guardrail(event["claim_text"], guardrail_id=gid, guardrail_version=gver, bedrock_client=client)}
    return {"mode": "offline_smt_verifier", **verify_underwriting_claim(event.get("facts") or {}, event.get("llm_claim") or {})}
