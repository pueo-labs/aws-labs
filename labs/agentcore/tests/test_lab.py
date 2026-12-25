"""Offline tests for labs/agentcore (template cfn-lint, Cedar policy, engine, catalog preview)."""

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

from src.desk_engine import DeskEngine  # noqa: E402

from shared.aws_labs_core.lifecycle import run_cfn_lint  # noqa: E402


class EquipmentDeskLabTests(unittest.TestCase):
    def test_template_passes_strict_cfn_lint(self) -> None:
        ok, errs = run_cfn_lint(
            LAB_ROOT / "infra" / "template.yaml",
            parameters=[
                "RunId=EqDemo01",
                "SandboxConfirm=yes-sandbox",
                "CallerPrincipalArn=arn:aws:iam::123456789012:role/SandboxOperator",
            ],
        )
        self.assertTrue(ok, f"cfn-lint errors: {errs}")

    def test_standard_allow_and_restricted_deny(self) -> None:
        engine = DeskEngine.from_fixtures()
        res_ok = engine.call_via_gateway(
            "reserve_equipment", {"item_id": "REC-204", "gear_tier": "standard", "crew_id": "CREW-401"}
        )
        self.assertTrue(res_ok["reserved"])
        self.assertEqual(len(engine.lambda_invocations), 1)

        res_deny = engine.call_via_gateway(
            "reserve_equipment", {"item_id": "CAM-900", "gear_tier": "restricted", "crew_id": "CREW-401"}
        )
        self.assertEqual(res_deny["policy_effect"], "DENY")
        self.assertEqual(res_deny["jsonrpc_code"], -32002)
        self.assertFalse(res_deny["backend_invoked"])
        # Lambda invocation count MUST NOT increase on Policy DENY.
        self.assertEqual(len(engine.lambda_invocations), 1)

    def test_plan_and_offline_validate_scripts(self) -> None:
        plan_proc = subprocess.run(
            [sys.executable, str(LAB_ROOT / "scripts" / "plan.py"), "--run-id", "EqDemo01"],
            capture_output=True,
            text=True,
            check=True,
        )
        plan = json.loads(plan_proc.stdout)
        self.assertEqual(plan["lab"], "agentcore")
        self.assertEqual(len(plan["template_digest_sha256"]), 64)

        val_proc = subprocess.run(
            [sys.executable, str(LAB_ROOT / "scripts" / "validate.py"), "--run-id", "EqDemo01", "--offline"],
            capture_output=True,
            text=True,
            check=True,
        )
        receipt = json.loads(val_proc.stdout)
        self.assertTrue(receipt["summary"]["passed"])
        self.assertEqual(receipt["live_status_label"], "simulated-offline")

        # Without --offline and no inventory, validate must fail nonzero.
        missing_proc = subprocess.run(
            [sys.executable, str(LAB_ROOT / "scripts" / "validate.py"), "--run-id", "NoRun99"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(missing_proc.returncode, 2)

    def test_offline_catalog_preview_exists_and_is_self_contained(self) -> None:
        preview_dir = REPO_ROOT / "catalog" / "agentcore"
        html = (preview_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("SIMULATED OFFLINE PREVIEW", html.upper())
        self.assertNotIn("https://", html)  # Zero external requests required
        self.assertTrue((preview_dir / "app.js").exists())
        self.assertTrue((preview_dir / "styles.css").exists())


if __name__ == "__main__":
    unittest.main()
