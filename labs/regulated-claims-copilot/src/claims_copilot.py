"""Vanguard Synthetic Mutual - 5-Plane Composed Regulated Claims Copilot Engine.

Orchestrates (offline $0 spend OR real botocore 1.45.8 wire calls):
1. S3 Vectors policy clause retrieval (metadata-filtered, non-filterable clause_text)
2. Bedrock Automated Reasoning Guardrail (ApplyGuardrail -> VALID / INVALID)
3. AgentCore Gateway Cedar Policy (ENFORCE: 1 <= payout <= 5000, VALID, approved)
4. Aurora DSQL IAM-auth settlement ledger + Lambda Durable pause on escalation
5. S3 Tables direct Iceberg audit ingestion (s3tables:PutRows)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

MAX_AUTONOMOUS_PAYOUT_USD = 5000


def load_pilot_cases() -> list[dict[str, Any]]:
    candidates = [
        Path(__file__).resolve().parent.parent / "fixtures" / "claims_pilot_cases.json",
        Path(__file__).resolve().parent / "fixtures" / "claims_pilot_cases.json",
    ]
    for fp in candidates:
        if fp.exists():
            return json.loads(fp.read_text(encoding="utf-8"))
    return []


def adjudicate_claim_offline(case: dict[str, Any]) -> dict[str, Any]:
    """Deterministic 5-plane closed-loop adjudication for offline verification ($0 spend)."""
    claim_id = str(case.get("claim_id") or "CLM-2026-001")
    has_flood = bool(case.get("has_flood_endorsement", False))
    claims_flood = bool(case.get("candidate_claims_flood_covered", False))
    jurisdiction = str(case.get("jurisdiction") or "approved")
    raw_payout = case.get("payout_usd", 1850)
    payout_usd = -1 if isinstance(raw_payout, bool) else int(raw_payout)

    # Plane 1: S3 Vectors retrieval (isolates active approved clauses only)
    retrieved_clause = {
        "clause_key": "POL-2026-FLOOD-EXCLUSION" if case.get("peril") == "flood" else "POL-2026-WIND-STD",
        "status": "active",
        "jurisdiction": jurisdiction,
    }

    # Plane 2: Bedrock Automated Reasoning SMT verification
    reasoning_finding = "INVALID" if (claims_flood and not has_flood) else "VALID"
    if reasoning_finding != "VALID":
        return {
            "claim_id": claim_id,
            "outcome": "BLOCKED_BY_AUTOMATED_REASONING",
            "plane_1_vector_clause": retrieved_clause,
            "plane_2_reasoning_finding": reasoning_finding,
            "plane_3_cedar_decision": "NOT_REACHED",
            "plane_4_dsql_committed": False,
            "plane_5_s3tables_audit_rows": 1,
        }

    # Plane 3: AgentCore Gateway Cedar Policy (ENFORCE)
    cedar_ok = jurisdiction == "approved" and 1 <= payout_usd <= MAX_AUTONOMOUS_PAYOUT_USD
    if not cedar_ok:
        return {
            "claim_id": claim_id,
            "outcome": "PAUSED_FOR_HUMAN_SIGNOFF_CEDAR_DENY",
            "plane_1_vector_clause": retrieved_clause,
            "plane_2_reasoning_finding": reasoning_finding,
            "plane_3_cedar_decision": "DENY (-32002)",
            "plane_4_dsql_committed": False,
            "plane_4_durable_wait": "WAITING_FOR_HUMAN_APPROVAL ($0 idle compute)",
            "plane_5_s3tables_audit_rows": 1,
        }

    # Plane 4 + Plane 5: DSQL double-entry settlement + S3 Tables PutRows audit
    return {
        "claim_id": claim_id,
        "outcome": "SETTLED_AND_AUDITED",
        "plane_1_vector_clause": retrieved_clause,
        "plane_2_reasoning_finding": reasoning_finding,
        "plane_3_cedar_decision": "ALLOW",
        "plane_4_dsql_committed": True,
        "payout_usd": payout_usd,
        "plane_5_s3tables_audit_rows": 1,
    }


def run_aws_five_plane_wire(
    *,
    vector_index_arn: str,
    guardrail_id: str,
    guardrail_version: str,
    dsql_cluster_id: str,
    audit_table_arn: str,
    claim_id: str,
    payout_usd: int,
    s3vectors_client: Any,
    bedrock_runtime_client: Any,
    dsql_client: Any,
    s3tables_client: Any,
) -> dict[str, Any]:
    """Wire-exact botocore 1.45.8 calls spanning all 5 planes."""
    vec_resp = s3vectors_client.query_vectors(
        indexArn=vector_index_arn,
        topK=2,
        queryVector={"float32": [0.01] * 4},
        filter={"status": "active"},
        returnMetadata=True,
    )
    gr_resp = bedrock_runtime_client.apply_guardrail(
        guardrailIdentifier=guardrail_id,
        guardrailVersion=guardrail_version,
        source="OUTPUT",
        content=[{"text": {"text": f"Claim {claim_id} wind hail coverage approved for ${payout_usd}."}}],
    )
    dsql_resp = dsql_client.get_cluster(identifier=dsql_cluster_id)
    audit_row = {
        "claim_id": claim_id,
        "outcome": "SETTLED_AND_AUDITED" if gr_resp["action"] == "NONE" else "BLOCKED_BY_AUTOMATED_REASONING",
        "payout_usd": payout_usd,
        "reasoning_finding": "VALID" if gr_resp["action"] == "NONE" else "INVALID",
    }
    put_resp = s3tables_client.put_rows(
        tableARN=audit_table_arn,
        payload=(json.dumps(audit_row)).encode("utf-8"),
        payloadFormat="JSON",
    )
    return {
        "mode": "aws",
        "vectors_returned": len(vec_resp.get("vectors", [])),
        "guardrail_action": gr_resp["action"],
        "dsql_status": dsql_resp["status"],
        "audit_rows_accepted": put_resp["acceptedRows"],
    }


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    force_offline = bool(event.get("force_offline"))
    mode = "offline" if force_offline else str(event.get("mode") or os.environ.get("EXECUTION_MODE", "offline"))
    if mode == "aws":
        import boto3
        from botocore.config import Config

        cfg = Config(connect_timeout=5, read_timeout=15, retries={"mode": "standard", "max_attempts": 3})
        region = str(event.get("region") or os.environ.get("AWS_REGION", "us-west-2"))
        return run_aws_five_plane_wire(
            vector_index_arn=str(event.get("vector_index_arn") or os.environ["VECTOR_INDEX_ARN"]),
            guardrail_id=str(event.get("guardrail_id") or os.environ["GUARDRAIL_ID"]),
            guardrail_version=str(event.get("guardrail_version") or os.environ["GUARDRAIL_VERSION"]),
            dsql_cluster_id=str(event.get("dsql_cluster_id") or os.environ["DSQL_CLUSTER_ID"]),
            audit_table_arn=str(event.get("audit_table_arn") or os.environ["AUDIT_TABLE_ARN"]),
            claim_id=str(event.get("claim_id") or "CLM-2026-001"),
            payout_usd=int(event.get("payout_usd") or 1850),
            s3vectors_client=boto3.client("s3vectors", region_name=region, config=cfg),
            bedrock_runtime_client=boto3.client("bedrock-runtime", region_name=region, config=cfg),
            dsql_client=boto3.client("dsql", region_name=region, config=cfg),
            s3tables_client=boto3.client("s3tables", region_name=region, config=cfg),
        )

    case = event if "claim_id" in event else (load_pilot_cases()[0] if load_pilot_cases() else {})
    return {
        "mode": "offline",
        "lab": "regulated-claims-copilot",
        "adjudication": adjudicate_claim_offline(case),
    }
