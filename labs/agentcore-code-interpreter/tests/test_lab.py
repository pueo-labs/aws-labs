"""Offline tests for labs/agentcore-code-interpreter."""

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

from src.evaluator_rubric import run_fixture_suite  # noqa: E402

from shared.aws_labs_core.lifecycle import run_cfn_lint  # noqa: E402


class AgentCoreCodeInterpreterTests(unittest.TestCase):
    def test_cfn_lint_strict(self) -> None:
        ok, errs = run_cfn_lint(
            LAB_ROOT / "infra" / "template.yaml",
            parameters=["RunId=AcciDemo01", "SandboxConfirm=yes-sandbox"],
        )
        self.assertTrue(ok, f"cfn-lint errors: {errs}")

    def test_evaluator_rubric_controls(self) -> None:
        checks = run_fixture_suite()
        self.assertEqual(len(checks), 3)
        self.assertTrue(all(c["pass"] for c in checks), checks)

    def test_lifecycle_scripts_offline(self) -> None:
        val = json.loads(
            subprocess.check_output(
                [sys.executable, str(LAB_ROOT / "scripts" / "validate.py"), "--run-id", "AcciDemo01", "--offline"],
                text=True,
            )
        )
        self.assertTrue(val["summary"]["passed"])


if __name__ == "__main__":
    unittest.main()
