"""Offline tests for labs/s3-vectors-rag."""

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

from src.retriever import build_offline_index, deterministic_embed  # noqa: E402

from shared.aws_labs_core.lifecycle import run_cfn_lint  # noqa: E402


class S3VectorsLabTests(unittest.TestCase):
    def test_cfn_lint_strict(self) -> None:
        ok, errs = run_cfn_lint(
            LAB_ROOT / "infra" / "template.yaml",
            parameters=["RunId=VecDemo01", "SandboxConfirm=yes-sandbox"],
        )
        self.assertTrue(ok, f"cfn-lint errors: {errs}")

    def test_vector_retrieval_and_filter_controls(self) -> None:
        idx = build_offline_index()
        hits = idx.query_vectors(
            deterministic_embed("eGFR below 45 CYP3A4 inhibitor exclusion", dim=64),
            top_k=2,
            metadata_filter={"status": "active", "confidentiality": "approved_investigator"},
        )
        self.assertEqual(hits[0]["key"], "PROT-ONC-301-EXCLUSION")
        with self.assertRaises(ValueError):
            idx.query_vectors(deterministic_embed("test", dim=64), metadata_filter={"excerpt_text": "x"})

    def test_lifecycle_scripts_offline(self) -> None:
        plan = json.loads(
            subprocess.check_output(
                [sys.executable, str(LAB_ROOT / "scripts" / "plan.py"), "--run-id", "VecDemo01"], text=True
            )
        )
        self.assertEqual(plan["lab"], "s3-vectors-rag")
        val = json.loads(
            subprocess.check_output(
                [sys.executable, str(LAB_ROOT / "scripts" / "validate.py"), "--run-id", "VecDemo01", "--offline"],
                text=True,
            )
        )
        self.assertTrue(val["summary"]["passed"])


if __name__ == "__main__":
    unittest.main()
