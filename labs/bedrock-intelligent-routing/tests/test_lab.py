"""Offline tests for labs/bedrock-intelligent-routing."""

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

from src.router_sim import evaluate_routing  # noqa: E402

from shared.aws_labs_core.lifecycle import run_cfn_lint  # noqa: E402


class BedrockRoutingLabTests(unittest.TestCase):
    def test_cfn_lint_strict(self) -> None:
        ok, errs = run_cfn_lint(
            LAB_ROOT / "infra" / "template.yaml",
            parameters=["RunId=PrtrDemo01", "SandboxConfirm=yes-sandbox"],
        )
        self.assertTrue(ok, f"cfn-lint errors: {errs}")

    def test_routing_economics_and_misroute_control(self) -> None:
        res = evaluate_routing(complexity_threshold=0.65)
        self.assertEqual(res["misroutes"], 0)
        self.assertGreater(res["savings_pct"], 15.0)
        bad = evaluate_routing(complexity_threshold=0.99)
        self.assertGreaterEqual(bad["misroutes"], 2)

    def test_lifecycle_scripts_offline(self) -> None:
        val = json.loads(
            subprocess.check_output(
                [sys.executable, str(LAB_ROOT / "scripts" / "validate.py"), "--run-id", "PrtrDemo01", "--offline"],
                text=True,
            )
        )
        self.assertTrue(val["summary"]["passed"])


if __name__ == "__main__":
    unittest.main()
