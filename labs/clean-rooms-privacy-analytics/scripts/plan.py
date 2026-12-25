#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
from shared.aws_labs_core.lab_cli import run_plan_cli  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(
        run_plan_cli(
            LAB_ROOT,
            stack_prefix="crdp",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.25,
                "measured": False,
                "single_run": {
                    "clean_rooms_crpu_queries": {"estimate_usd": 0.04},
                    "glue_and_s3_1day": {"estimate_usd": 0.001},
                    "total_estimate_usd": 0.041,
                },
                "idle_day": {"estimate_usd": 0.0},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.0},
            },
            permissions_summary=["Operator IAM permissions for Clean Rooms Collaboration, Membership, and ConfiguredTable"],
            short_lived_resources=[
                "AWS::CleanRooms::Collaboration + Membership",
                "AWS::CleanRooms::ConfiguredTable + PrivacyBudgetTemplate (DIFFERENTIAL_PRIVACY)",
                "AWS::Glue::Database + Table + AWS::S3::Bucket (1-day expiry)",
            ],
            could_incur_charges=["AWS Clean Rooms query compute (CRPUs)", "S3/Glue requests"],
        )
    )
