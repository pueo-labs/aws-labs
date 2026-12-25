#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
for p in (str(LAB_ROOT), str(LAB_ROOT.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.retriever import build_offline_index, deterministic_embed, run_live_validation

from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict]:
    idx = build_offline_index()
    q_dose = deterministic_embed("oral dose hepatic panel monitoring Day 14", dim=64)
    hits_active = idx.query_vectors(
        q_dose, top_k=2, metadata_filter={"status": "active", "confidentiality": "approved_investigator"}
    )

    q_dsmb = deterministic_embed("unblinded DSMB interim safety cardiac troponin", dim=64)
    hits_filtered = idx.query_vectors(
        q_dsmb, top_k=3, metadata_filter={"status": "active", "confidentiality": "approved_investigator"}
    )
    leaked_dsmb = any(h["key"] == "PROT-CARD-204-BIOMARKER" for h in hits_filtered)
    leaked_retired = any(h["key"] == "PROT-ONC-109-RETIRED" for h in hits_filtered)

    non_filterable_blocked = False
    try:
        idx.query_vectors(q_dose, metadata_filter={"excerpt_text": "Cohort B"})
    except ValueError:
        non_filterable_blocked = True

    return [
        {"id": "positive_active_protocol_top1", "pass": bool(hits_active) and hits_active[0]["key"] == "PROT-ONC-301-DOSING"},
        {"id": "negative_metadata_filter_blocks_retired_and_dsmb", "pass": (not leaked_dsmb) and (not leaked_retired)},
        {"id": "negative_non_filterable_key_rejected", "pass": non_filterable_blocked},
    ]


def _live_checks(_run_id: str, inv: dict, region: str) -> list[dict]:
    index_arn = inv["outputs"]["VectorIndexArn"]
    s3v = boto3.client("s3vectors", region_name=region)
    brk = boto3.client("bedrock-runtime", region_name=region)
    return run_live_validation(index_arn, s3vectors_client=s3v, bedrock_client=brk)


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            live_runner=_live_checks,
            negative_control_desc="Metadata filter excludes retired/DSMB protocols; non-filterable key rejected",
        )
    )
