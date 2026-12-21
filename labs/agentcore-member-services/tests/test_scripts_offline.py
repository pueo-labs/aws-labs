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
sys.path.insert(0, str(SCRIPTS))

from common import redact_account_ids  # noqa: E402
from validate import _mcp_endpoint  # noqa: E402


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
        self.assertEqual(plan["live_status_label"], "live-verified")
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
                    "--redact",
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
            self.assertEqual(deny["detail"]["auto_disburse_2500_effect"], "ALLOW")
            self.assertEqual(deny["detail"]["policy_effect_12000"], "DENY")
            self.assertEqual(deny["detail"]["ledger_mutation_count_after_2500"], 1)
            self.assertEqual(deny["detail"]["ledger_mutation_count_after_12000"], 1)

    def test_invalid_run_id_rejected(self) -> None:
        for bad_id in ("bad-id", "bad_id", "1startsWithDigit"):
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / "plan.py"), "--run-id", bad_id],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)

    def test_deploy_refuses_without_sandbox_confirm(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "deploy.py"),
                "--run-id",
                "DemoRun01",
                "--sandbox-confirm",
                "no",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)

    def test_destroy_refuses_missing_inventory(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "destroy.py"), "--run-id", "MissingRun99"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)

    def test_mcp_endpoint_avoids_double_mcp(self) -> None:
        self.assertEqual(_mcp_endpoint("https://example.aws/mcp"), "https://example.aws/mcp")
        self.assertEqual(_mcp_endpoint("https://example.aws/mcp/"), "https://example.aws/mcp")
        self.assertEqual(_mcp_endpoint("https://example.aws"), "https://example.aws/mcp")

    def test_redact_account_ids(self) -> None:
        raw = '{"arn":"arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/gw-1","account_id":"123456789012"}'
        scrubbed = redact_account_ids(raw)
        self.assertNotIn("123456789012", scrubbed)
        self.assertIn("<account-id>", scrubbed)


if __name__ == "__main__":
    unittest.main()
