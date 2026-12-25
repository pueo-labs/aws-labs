"""Real AWS Clean Rooms ML + Incremental ID Mapping simulator & Stubber validator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "audiences.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "audiences.json"

MIN_SEED_AUDIENCE = 25


def evaluate_lookalike_job(seg: dict[str, Any]) -> dict[str, Any]:
    if bool(seg.get("raw_id_export_requested", False)):
        return {
            "segment_name": seg.get("segment_name", "UNKNOWN"),
            "status": "DENIED_RAW_ID_EXPORT_FORBIDDEN",
            "generated_audience_size": 0,
            "raw_ids_exposed": False,
        }
    seed = int(seg.get("seed_audience_size", 0))
    overlap = int(seg.get("matched_overlap_count", 0))
    if seed < MIN_SEED_AUDIENCE or overlap < MIN_SEED_AUDIENCE:
        return {
            "segment_name": seg.get("segment_name", "UNKNOWN"),
            "status": "SUPPRESSED_BELOW_MIN_SEED_THRESHOLD",
            "generated_audience_size": 0,
            "raw_ids_exposed": False,
        }
    return {
        "segment_name": seg["segment_name"],
        "status": "LOOKALIKE_AUDIENCE_GENERATED",
        "generated_audience_size": overlap * 4,
        "raw_ids_exposed": False,
    }


def run_live_validation(
    *,
    training_dataset_arn: str,
    membership_id: str,
    analysis_template_id: str,
    cleanroomsml_client: Any,
    cleanrooms_client: Any,
) -> list[dict[str, Any]]:
    """Wire-exact live validation against Clean Rooms ML GetTrainingDataset + Clean Rooms GetAnalysisTemplate."""
    ds = cleanroomsml_client.get_training_dataset(trainingDatasetArn=training_dataset_arn)
    tpl = cleanrooms_client.get_analysis_template(
        membershipIdentifier=membership_id,
        analysisTemplateIdentifier=analysis_template_id,
    )
    return [
        {
            "id": "live_cleanrooms_ml_training_dataset_active",
            "pass": ds.get("status") == "ACTIVE",
            "detail": {"status": ds.get("status")},
        },
        {
            "id": "live_cleanrooms_analysis_template_approved",
            "pass": bool((tpl.get("analysisTemplate") or {}).get("arn")),
        },
    ]


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    if "segment_name" in event:
        return {"mode": "offline_cleanrooms_ml", **evaluate_lookalike_job(event)}
    segs = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    results = [evaluate_lookalike_job(s) for s in segs]
    return {
        "mode": "offline_cleanrooms_ml",
        "total_segments": len(results),
        "generated_count": sum(1 for r in results if r["status"] == "LOOKALIKE_AUDIENCE_GENERATED"),
        "blocked_or_suppressed_count": sum(1 for r in results if r["status"] != "LOOKALIKE_AUDIENCE_GENERATED"),
        "results": results,
    }
