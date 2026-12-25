#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
for p in (str(LAB_ROOT), str(LAB_ROOT.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.reasoning_verifier import run_all_cases  # noqa: E402

from shared.aws_labs_core.lab_cli import run_validate_cli  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(
        run_validate_cli(
            LAB_ROOT,
            offline_runner=lambda _rid: run_all_cases(),
            negative_control_desc="Hallucinated flood coverage and under-deductible coastal claims mathematically refuted (INVALID)",
        )
    )
