#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
sys.path.insert(0, str(LAB_ROOT / "src"))

from claims_copilot import adjudicate_claim_offline, load_pilot_cases  # type: ignore[import-not-found]

from shared.aws_labs_core.lab_cli import run_validate_cli


def _offline_checks(_run_id: str) -> list[dict[str, Any]]:
    cases = load_pilot_cases()
    checks = []
    for case in cases:
        res = adjudicate_claim_offline(case)
        checks.append(
            {
                "id": f"case_{case['claim_id']}_{case['expected_outcome'].lower()}",
                "pass": res["outcome"] == case["expected_outcome"] and res["plane_5_s3tables_audit_rows"] == 1,
                "actual_outcome": res["outcome"],
            }
        )
    return checks


if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=_offline_checks,
            negative_control_desc="Flood hallucinations refuted by Automated Reasoning and >$5,000 / unlicensed payouts blocked by Cedar (-32002)",
        )
    )
