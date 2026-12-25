"""Symbolic underwriting verifier mirroring Bedrock Automated Reasoning Checks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "underwriting_cases.json"


def verify_underwriting_claim(facts: dict[str, Any], claim: dict[str, Any]) -> dict[str, Any]:
    """Evaluate formal underwriting rules with VALID / INVALID / SATISFIABLE findings."""
    violations: list[dict[str, str]] = []
    assumptions_needed: list[str] = []

    has_flood = facts.get("has_flood_endorsement")
    coastal = facts.get("coastal_zone")
    roof_age = facts.get("roof_age_years")
    claim_flood = claim.get("flood_covered")
    claim_ded = claim.get("wind_deductible_pct")

    # Rule R00000000001: (=> (not has_flood_endorsement) (not flood_covered))
    if claim_flood is True:
        if has_flood is False:
            violations.append({"rule": "R00000000001", "reason": "Flood damage cannot be covered without flood endorsement."})
        elif has_flood is None:
            assumptions_needed.append("has_flood_endorsement == True")

    # Rule R00000000002: (=> coastal_zone (>= wind_deductible_pct 5))
    if coastal is True and claim_ded is not None and int(claim_ded) < 5:
        violations.append({"rule": "R00000000002", "reason": "Coastal Wind Zone A requires >= 5% wind deductible."})

    # Rule R00000000003: (=> (> roof_age_years 20) (>= wind_deductible_pct 3))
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
    return verify_underwriting_claim(event.get("facts") or {}, event.get("llm_claim") or {})
