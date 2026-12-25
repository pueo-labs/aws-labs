"""Tests for Issue #1 and Issue #8 10x hardening gates ($0.00 AWS spend)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.prove_all_cedar import prove_all, prove_regulated_claims_copilot, prove_strands_lakehouse


def test_prove_all_four_cedar_labs_and_catch_mutants() -> None:
    summary = prove_all()
    assert summary["all_verified"] is True, json.dumps(summary, indent=2)
    assert summary["cedar_labs_proved"] == 4
    assert summary["total_boundary_cases"] >= 35

    # Mutant test on strands-agentcore-lakehouse (raising cap from 500 to 5000)
    st_tpl = (REPO_ROOT / "labs" / "strands-agentcore-lakehouse" / "infra" / "template.yaml").read_text(encoding="utf-8")
    st_mut = st_tpl.replace("<= 500", "<= 5000").replace("> 500", "> 5000")
    assert prove_strands_lakehouse(template_text=st_mut)["verified"] is False

    # Mutant test on regulated-claims-copilot (removing reasoning_finding == VALID check)
    rc_tpl = (REPO_ROOT / "labs" / "regulated-claims-copilot" / "infra" / "template.yaml").read_text(encoding="utf-8")
    rc_mut = rc_tpl.replace('context.input.reasoning_finding == "VALID" &&', "").replace('context.input.reasoning_finding != "VALID" ||', "")
    assert prove_regulated_claims_copilot(template_text=rc_mut)["verified"] is False


def test_claim_audit_passes_all_15_labs() -> None:
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "aws_research.py"), "claim-audit"],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["passed"] is True, data["issues"]
    assert data["lab_count"] >= 15


def test_lab_ctl_one_touch_offline_run_across_flagship_labs() -> None:
    for slug in ("agentcore", "s3-vectors-rag", "regulated-claims-copilot"):
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tools" / "lab_ctl.py"), "run", "--lab", slug, "--run-id", "OneTouch01", "--offline"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        assert data["summary"]["passed"] is True
        assert data["summary"]["clean"] is True
        assert data["aws_spend_usd"] == 0.0
        assert data["policy_gate_passed"] is True
        assert len(data["template_digest_sha256"]) == 64
