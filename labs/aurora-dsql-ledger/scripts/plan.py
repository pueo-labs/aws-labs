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
            stack_prefix="dsql",
            price_card={
                "label": "estimate_unmeasured",
                "date": "2026-12-24",
                "currency": "USD",
                "target_under": 0.15,
                "measured": False,
                "single_run": {
                    "aurora_dsql_dpu": {"estimate_usd": 0.01},
                    "lambda_and_logs": {"estimate_usd": 0.002},
                    "total_estimate_usd": 0.012,
                },
                "idle_day": {"estimate_usd": 0.0, "notes": "Serverless DSQL scales compute to zero when idle."},
                "persistent_charges_if_not_destroyed": {"estimate_usd_per_day": 0.001},
            },
            permissions_summary=["ClearingLambdaRole: dsql:DbConnectAdmin scoped strictly to ClearingDsqlCluster ARN (zero static passwords)"],
            short_lived_resources=[
                "AWS::DSQL::Cluster (DeletionProtectionEnabled: false)",
                "AWS::Lambda::Function + LogGroup (1-day retention) + IAM Role",
            ],
            could_incur_charges=["Aurora DSQL Distributed Processing Units (DPUs)", "Aurora DSQL storage", "Lambda & CloudWatch Logs"],
        )
    )
