"""Offline tests for labs/s3-tables-lakehouse."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = LAB_ROOT.parent.parent
for p in (str(LAB_ROOT), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.lakehouse_sim import simulate_query  # noqa: E402

from shared.aws_labs_core.lifecycle import run_cfn_lint  # noqa: E402


class S3TablesLakehouseTests(unittest.TestCase):
    def test_cfn_lint_strict(self) -> None:
        ok, errs = run_cfn_lint(
            LAB_ROOT / "infra" / "template.yaml",
            parameters=["RunId=TblDemo01", "SandboxConfirm=yes-sandbox"],
        )
        self.assertTrue(ok, f"cfn-lint errors: {errs}")

    def test_partition_pruning_and_cutoff_economics(self) -> None:
        pruned = simulate_query(shipment_date="2026-12-20", corridor_id="NRT-SEA")
        self.assertEqual(pruned["status"], "SUCCEEDED")
        self.assertEqual(pruned["partitions_scanned"], 1)

        blocked = simulate_query()
        self.assertEqual(blocked["status"], "CANCELLED_BY_WORKGROUP_CUTOFF")

    def test_lifecycle_scripts_offline(self) -> None:
        plan = json.loads(
            subprocess.check_output(
                [sys.executable, str(LAB_ROOT / "scripts" / "plan.py"), "--run-id", "TblDemo01"], text=True
            )
        )
        self.assertEqual(plan["lab"], "s3-tables-lakehouse")
        val = json.loads(
            subprocess.check_output(
                [sys.executable, str(LAB_ROOT / "scripts" / "validate.py"), "--run-id", "TblDemo01", "--offline"],
                text=True,
            )
        )
        self.assertTrue(val["summary"]["passed"])


if __name__ == "__main__":
    unittest.main()
