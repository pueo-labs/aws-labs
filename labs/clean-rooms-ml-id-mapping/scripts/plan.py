#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
from shared.aws_labs_core.lab_cli import run_plan_cli

if __name__ == "__main__":
    raise SystemExit(
        run_plan_cli(
            LAB_ROOT,
            stack_prefix="crml",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.16,
                "measured": False,
                "single_run": {
                    "clean_rooms_crpu_queries": {"estimate_usd": 0.032, "unit": "32-CRPU x 60s minimum floor"},
                    "clean_rooms_ml_lookalike": {"estimate_usd": 0.01, "unit": "$0.20 per 1,000 lookalike records"},
                    "entity_resolution_id_mapping": {"estimate_usd": 0.005, "unit": "$0.25 per 1,000 ID-mapped records"},
                    "glue_and_s3_1day": {"estimate_usd": 0.001, "unit": "Glue Catalog + 1-day S3 lifecycle"},
                    "lambda_and_logs": {"estimate_usd": 0.001},
                    "total_estimate_usd": 0.049,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "Zero idle compute; pay only per Clean Rooms query / ML audience job."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.001},
            },
            permissions_summary=[
                "EntityResolutionRole scoped strictly to MediaGlueDb/InteractionsGlueTable and MediaDataBucket",
                "CleanRoomsMlRole scoped read-only to Glue catalog & MediaDataBucket for TrainingDataset ingestion",
            ],
            short_lived_resources=[
                "AWS::CleanRooms::Collaboration + Membership + IdNamespaceAssociation + IdMappingTable + AnalysisTemplate",
                "AWS::EntityResolution::SchemaMapping + 2 IdNamespaces + IdMappingWorkflow (RULE_BASED)",
                "AWS::CleanRoomsML::TrainingDataset + AWS::Glue::Database/Table + S3 Bucket (TLS, 1d) + Lambda",
            ],
            could_incur_charges=[
                "Clean Rooms CRPU query floor ($0.032/query)",
                "Clean Rooms ML lookalike jobs & Entity Resolution ID mapping",
                "Lambda invocations & CloudWatch Logs",
            ],
        )
    )
