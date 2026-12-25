#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
sys.path.insert(0, str(LAB_ROOT / "src"))

from metadata_auditor import lambda_handler  # type: ignore[import-not-found]

from shared.aws_labs_core.lifecycle import load_manifest, run_cfn_lint


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate S3 Metadata V2 PII governance lab")
    parser.add_argument("--run-id", default="MetaVal01")
    parser.add_argument("--offline", action="store_true", help="Zero-AWS-spend offline validation")
    args = parser.parse_args()

    manifest = load_manifest(LAB_ROOT)
    lint_ok, lint_findings = run_cfn_lint(
        LAB_ROOT / "infra" / "template.yaml",
        parameters=[f"RunId={args.run_id}", "SandboxConfirm=yes-sandbox", "BucketSuffix=metaval01", "LogRetentionDays=7"],
    )
    pos = lambda_handler({"mode": "offline", "partition_pruned": True}, None)["audit"]
    neg = lambda_handler({"mode": "offline", "partition_pruned": False}, None)["audit"]

    checks = [
        {"name": "cfn_lint_s3_metadata_v2_clean", "passed": lint_ok, "findings": lint_findings},
        {
            "name": "positive_control_flags_exact_pii_violations",
            "passed": pos["status"] == "SUCCEEDED" and pos["violation_count"] == 2 and pos["compliant_count"] == 2,
            "violation_count": pos["violation_count"],
        },
        {
            "name": "negative_control_athena_100mb_cutoff_cancels_unpruned_scan",
            "passed": neg["status"] == "CANCELLED_BY_WORKGROUP_CUTOFF",
            "bytes_scanned": neg["bytes_scanned"],
        },
    ]
    passed = all(c["passed"] for c in checks)
    print(
        json.dumps(
            {
                "lab": manifest["slug"],
                "run_id": args.run_id,
                "mode": "offline" if args.offline else "live",
                "summary": {"passed": passed, "check_count": len(checks)},
                "checks": checks,
            },
            indent=2,
        )
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
