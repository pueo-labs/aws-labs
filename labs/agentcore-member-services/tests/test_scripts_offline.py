"""Offline plan + validate script tests (zero AWS credentials)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = LAB_ROOT / "scripts"


class ScriptOfflineTests(unittest.TestCase):
    def test_plan_outputs_digest_and_price_card(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "plan.py"), "--run-id", "DemoRun01"],
            capture_output=True,
            text=True,
            check=True,
        )
        plan = json.loads(proc.stdout)
        self.assertEqual(plan["stage"], "Plan")
        self.assertEqual(plan["run_id"], "DemoRun01")
        self.assertEqual(len(plan["template_digest_sha256"]), 64)
        self.assertFalse(plan["price_card"]["measured"])
        self.assertEqual(plan["live_status_label"], "ready-for-sandbox-test")
        self.assertIn("AWS::BedrockAgentCore::Gateway", plan["short_lived_resources"])

    def test_validate_offline_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "receipt.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "validate.py"),
                    "--run-id",
                    "DemoRun01",
                    "--offline",
                    "--out",
                    str(out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            receipt = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(receipt["mode"], "offline")
            self.assertIn("SIMULATED", receipt["label"])
            self.assertTrue(receipt["summary"]["passed"])
            ids = {c["id"] for c in receipt["checks"]}
            self.assertIn("w2_disburse_policy_deny", ids)
            deny = next(c for c in receipt["checks"] if c["id"] == "w2_disburse_policy_deny")
            self.assertEqual(deny["detail"]["ledger_mutation_count_after"], 0)

    def test_invalid_run_id_rejected(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "plan.py"), "--run-id", "bad-id"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
