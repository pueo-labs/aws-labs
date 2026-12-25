#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

import boto3

LAB_ROOT = Path(__file__).resolve().parent.parent
for p in (str(LAB_ROOT), str(LAB_ROOT.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.ledger_engine import run_fixture_scenario, run_live_validation

from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict]:
    out = run_fixture_scenario()
    r0, r1, r2 = out["results"]
    return [
        {"id": "positive_occ_conflict_recovers_and_commits", "pass": r0["status"] == "COMMITTED" and out["occ_retries_handled"] == 2},
        {"id": "positive_idempotent_replay_no_double_debit", "pass": r1["status"] == "IDEMPOTENT_REPLAY" and out["balances"]["BANK-A-SETTLE"] == 375000},
        {"id": "negative_overdraft_rejected_balance_invariant", "pass": r2["status"] == "REJECTED_INSUFFICIENT_FUNDS" and out["initial_total_cents"] == out["final_total_cents"]},
    ]


def _live_checks(_run_id: str, inv: dict, region: str) -> list[dict]:
    client = boto3.client("dsql", region_name=region)
    return run_live_validation(inv["outputs"]["DsqlClusterIdentifier"], region, dsql_client=client)


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            live_runner=_live_checks,
            negative_control_desc="Overdraft rejected and duplicate idempotency key prevented with strict balance conservation",
        )
    )
