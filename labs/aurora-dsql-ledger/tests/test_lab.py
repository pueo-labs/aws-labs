"""Offline tests for labs/aurora-dsql-ledger."""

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

from src.ledger_engine import run_fixture_scenario  # noqa: E402

from shared.aws_labs_core.lifecycle import run_cfn_lint  # noqa: E402


class AuroraDsqlLabTests(unittest.TestCase):
    def test_cfn_lint_strict(self) -> None:
        ok, errs = run_cfn_lint(
            LAB_ROOT / "infra" / "template.yaml",
            parameters=["RunId=DsqlDemo01", "SandboxConfirm=yes-sandbox"],
        )
        self.assertTrue(ok, f"cfn-lint errors: {errs}")

    def test_occ_retries_and_double_entry_invariant(self) -> None:
        out = run_fixture_scenario()
        self.assertEqual(out["initial_total_cents"], out["final_total_cents"])
        self.assertEqual(out["occ_retries_handled"], 2)
        self.assertEqual(out["results"][0]["status"], "COMMITTED")
        self.assertEqual(out["results"][1]["status"], "IDEMPOTENT_REPLAY")
        self.assertEqual(out["results"][2]["status"], "REJECTED_INSUFFICIENT_FUNDS")

    def test_lifecycle_scripts_offline(self) -> None:
        plan = json.loads(
            subprocess.check_output(
                [sys.executable, str(LAB_ROOT / "scripts" / "plan.py"), "--run-id", "DsqlDemo01"], text=True
            )
        )
        self.assertEqual(plan["lab"], "aurora-dsql-ledger")
        val = json.loads(
            subprocess.check_output(
                [sys.executable, str(LAB_ROOT / "scripts" / "validate.py"), "--run-id", "DsqlDemo01", "--offline"],
                text=True,
            )
        )
        self.assertTrue(val["summary"]["passed"])


if __name__ == "__main__":
    unittest.main()
