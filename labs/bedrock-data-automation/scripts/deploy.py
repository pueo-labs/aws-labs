#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
from shared.aws_labs_core.lab_cli import run_deploy_cli

if __name__ == "__main__":
    raise SystemExit(
        run_deploy_cli(
            LAB_ROOT,
            stack_prefix="bda",
            lambda_output_keys=("RouterFunctionName",),
            s3_fixture_uploads=[("ClaimsBucketName", "fixtures/bda_extractions.json", "inputs/bda_extractions.json")],
        )
    )
