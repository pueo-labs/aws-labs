#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT.parent.parent))
sys.path.insert(0, str(LAB_ROOT / "src"))

from supply_agent import lambda_handler, load_scenarios  # type: ignore[import-not-found]

from shared.aws_labs_core.lifecycle import load_manifest, run_cfn_lint


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Strands AgentCore Runtime + S3 Tables PutRows lab")
    parser.add_argument("--run-id", default="StrandsVal01")
    parser.add_argument("--offline", action="store_true", help="Zero-AWS-spend offline validation")
    args = parser.parse_args()

    manifest = load_manifest(LAB_ROOT)
    lint_ok, lint_findings = run_cfn_lint(
        LAB_ROOT / "infra" / "template.yaml",
        parameters=[f"RunId={args.run_id}", "SandboxConfirm=yes-sandbox", "LogRetentionDays=7"],
    )

    scenarios = load_scenarios()
    results = []
    all_matched = True
    for sc in scenarios:
        out = lambda_handler(
            {
                "mode": "offline",
                "event_id": sc["event_id"],
                "sku": sc["sku"],
                "warehouse_zone": sc["warehouse_zone"],
                "quantity": sc["quantity"],
            },
            None,
        )
        matched = out["authorization"]["decision"] == sc["expected_decision"]
        if sc["expected_decision"] == "ALLOW":
            matched = matched and out["s3_tables_putrows"]["accepted_rows"] == 1
        else:
            matched = matched and out["s3_tables_putrows"]["executed"] is False
        if not matched:
            all_matched = False
        results.append({"event_id": sc["event_id"], "expected": sc["expected_decision"], "actual": out["authorization"]["decision"], "matched": matched})

    checks = [
        {"name": "cfn_lint_agentcore_runtime_and_s3_tables_clean", "passed": lint_ok, "findings": lint_findings},
        {"name": "cedar_positive_and_negative_controls_match", "passed": all_matched and len(scenarios) == 3, "scenarios": results},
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
