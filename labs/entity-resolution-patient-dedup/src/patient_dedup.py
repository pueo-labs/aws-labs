"""Real AWS Entity Resolution (RULE_MATCHING) + S3 Tables MPI engine & offline simulator."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "patients.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "patients.json"


def resolve_patient_records_offline(records: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Deterministic mirror of ExactHashedEmailAndDob and ExactFullNameAndDob rules."""
    rows = records if records is not None else json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    by_email_dob: dict[tuple[str, str], str] = {}
    by_name_dob: dict[tuple[str, str, str], str] = {}
    linked: list[dict[str, Any]] = []

    for r in rows:
        email = str(r.get("email_sha256") or "").strip().lower()
        dob = str(r.get("dob") or "").strip()
        fn = str(r.get("first_name") or "").strip().lower()
        ln = str(r.get("last_name") or "").strip().lower()

        match_id = by_email_dob.get((email, dob))
        rule = "ExactHashedEmailAndDob"
        if not match_id:
            match_id = by_name_dob.get((fn, ln, dob))
            rule = "ExactFullNameAndDob"
        if not match_id:
            seed = f"{email}|{dob}|{fn}|{ln}"
            match_id = "MPI-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12].upper()
            rule = "NewGoldenCluster"

        if email and dob:
            by_email_dob[(email, dob)] = match_id
        if fn and ln and dob:
            by_name_dob[(fn, ln, dob)] = match_id
        linked.append({"record_id": r["record_id"], "match_id": match_id, "matched_rule": rule})

    unique_clusters = len({x["match_id"] for x in linked})
    return {
        "mode": "offline_entity_resolution",
        "input_records": len(rows),
        "golden_patient_clusters": unique_clusters,
        "duplicates_merged": len(rows) - unique_clusters,
        "links": linked,
    }


def run_live_validation(
    *,
    workflow_name: str,
    golden_table_arn: str,
    er_client: Any,
    s3tables_client: Any,
) -> list[dict[str, Any]]:
    """Wire-exact live validation against Entity Resolution StartMatchingJob/GetMatchId + S3 Tables PutRows."""
    started = er_client.start_matching_job(workflowName=workflow_name)
    job_id = started["jobId"]
    job = er_client.get_matching_job(workflowName=workflow_name, jobId=job_id)
    mid = er_client.get_match_id(
        workflowName=workflow_name,
        record={
            "record_id": "CLINIC-A-101",
            "first_name": "Elena",
            "last_name": "Vargas",
            "email_sha256": "8c6976e5b5410415bde908bd4dee15df",
            "dob": "1984-05-12",
        },
        applyNormalization=True,
    )
    put = s3tables_client.put_rows(
        tableARN=golden_table_arn,
        payloadFormat="JSON",
        payload=json.dumps({"match_id": mid["matchId"], "record_id": "CLINIC-A-101", "matched_rule": mid.get("matchRule", "ExactHashedEmailAndDob")}).encode("utf-8"),
    )
    return [
        {
            "id": "live_entity_resolution_matching_job_and_match_id",
            "pass": job.get("status") == "SUCCEEDED" and bool(mid.get("matchId")),
            "detail": {"jobId": job_id, "matchId": mid.get("matchId")},
        },
        {
            "id": "live_s3tables_golden_mpi_putrows_accepted",
            "pass": int(put.get("acceptedRows", 0)) == 1,
        },
    ]


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    return resolve_patient_records_offline(event.get("records"))
