"""Sentinel Synthetic Financial Vault - S3 Metadata V2 & Athena Compliance Auditor.

Dual-mode engine:
- offline mode ($0 AWS spend): evaluates synthetic S3 Metadata V2 Iceberg journal
  records against KMS encryption, retention_class tagging, and Athena 100 MB scan
  cutoff guardrails.
- aws mode: inspects live S3 Metadata V2 config via s3:GetBucketMetadataConfiguration
  and submits partition-pruned SQL via athena:StartQueryExecution.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DEFAULT_BYTES_CUTOFF = 104_857_600  # 100 MB


def load_fixture_records() -> list[dict[str, Any]]:
    candidates = [
        Path(__file__).resolve().parent.parent / "fixtures" / "journal_events.json",
        Path(__file__).resolve().parent / "fixtures" / "journal_events.json",
    ]
    for fixture in candidates:
        if fixture.exists():
            return json.loads(fixture.read_text(encoding="utf-8"))
    return []


def audit_journal_records(
    records: list[dict[str, Any]],
    *,
    partition_pruned: bool = True,
    bytes_cutoff: int = DEFAULT_BYTES_CUTOFF,
) -> dict[str, Any]:
    """Evaluate S3 Metadata V2 journal rows with Athena bytes-scanned enforcement."""
    simulated_bytes_scanned = 11_500_000 if partition_pruned else 185_000_000
    if simulated_bytes_scanned > bytes_cutoff:
        return {
            "status": "CANCELLED_BY_WORKGROUP_CUTOFF",
            "partition_pruned": partition_pruned,
            "bytes_scanned": simulated_bytes_scanned,
            "bytes_cutoff": bytes_cutoff,
            "violations": [],
            "compliant_count": 0,
            "reason": "Query exceeded Athena WorkGroup BytesScannedCutoffPerQuery guardrail.",
        }

    violations: list[dict[str, Any]] = []
    compliant_keys: list[str] = []

    for rec in records:
        meta = rec.get("user_metadata") or {}
        classification = meta.get("classification", "unclassified")
        reasons: list[str] = []
        if classification == "restricted_pii":
            if rec.get("encryption_status") != "SSE-KMS":
                reasons.append("MISSING_SSE_KMS_FOR_RESTRICTED_PII")
            if not meta.get("retention_class"):
                reasons.append("MISSING_RETENTION_CLASS_TAG")
        if reasons:
            violations.append(
                {
                    "key": rec["key"],
                    "record_type": rec["record_type"],
                    "encryption_status": rec.get("encryption_status"),
                    "reasons": reasons,
                }
            )
        else:
            compliant_keys.append(rec["key"])

    return {
        "status": "SUCCEEDED",
        "partition_pruned": partition_pruned,
        "bytes_scanned": simulated_bytes_scanned,
        "bytes_cutoff": bytes_cutoff,
        "records_evaluated": len(records),
        "compliant_count": len(compliant_keys),
        "violation_count": len(violations),
        "violations": violations,
    }


def run_aws_metadata_audit(
    *,
    bucket_name: str,
    workgroup: str,
    query_string: str,
    region: str = "us-west-2",
    client_request_token: str | None = None,
    s3_client: Any = None,
    athena_client: Any = None,
) -> dict[str, Any]:
    """Real boto3 wire calls for S3 Metadata V2 inspection and Athena query execution."""
    import boto3
    from botocore.config import Config

    cfg = Config(connect_timeout=5, read_timeout=15, retries={"mode": "standard", "max_attempts": 3})
    s3 = s3_client or boto3.client("s3", region_name=region, config=cfg)
    athena = athena_client or boto3.client("athena", region_name=region, config=cfg)

    meta_resp = s3.get_bucket_metadata_configuration(Bucket=bucket_name)
    meta_cfg = meta_resp.get("GetBucketMetadataConfigurationResult", {}).get("MetadataConfigurationResult", {})

    q_kwargs: dict[str, Any] = {
        "QueryString": query_string,
        "WorkGroup": workgroup,
        "QueryExecutionContext": {"Database": "default"},
    }
    if client_request_token:
        q_kwargs["ClientRequestToken"] = client_request_token
    q_resp = athena.start_query_execution(**q_kwargs)
    return {
        "mode": "aws",
        "bucket": bucket_name,
        "workgroup": workgroup,
        "metadata_configuration": meta_cfg,
        "query_execution_id": q_resp["QueryExecutionId"],
    }


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    force_offline = bool(event.get("force_offline"))
    mode = "offline" if force_offline else str(event.get("mode") or os.environ.get("EXECUTION_MODE", "offline"))
    if mode == "aws":
        return run_aws_metadata_audit(
            bucket_name=str(event.get("bucket") or os.environ["VAULT_BUCKET"]),
            workgroup=str(event.get("workgroup") or os.environ["ATHENA_WORKGROUP"]),
            query_string=str(
                event.get("query_string")
                or "SELECT key, encryption_status FROM aws_s3_metadata.journal LIMIT 10"
            ),
            region=str(event.get("region") or os.environ.get("AWS_REGION", "us-west-2")),
            client_request_token=event.get("client_request_token"),
        )

    records = event.get("records") if isinstance(event.get("records"), list) else load_fixture_records()
    partition_pruned = bool(event.get("partition_pruned", True))
    bytes_cutoff = int(event.get("bytes_cutoff") or os.environ.get("BYTES_CUTOFF", DEFAULT_BYTES_CUTOFF))
    return {
        "mode": "offline",
        "lab": "s3-metadata-governance",
        "audit": audit_journal_records(
            records,
            partition_pruned=partition_pruned,
            bytes_cutoff=bytes_cutoff,
        ),
    }
