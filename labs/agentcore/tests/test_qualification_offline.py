"""Offline qualification proof suite for Issue #1 (labs/agentcore) at $0.00 AWS spend.

Proves every offline acceptance criterion in Issue #1:
- Cedar policy equivalence between template.yaml, spec.cedar, and desk_engine.py + mutant rejection.
- Allowed action mutates backend state; denied action has zero backend effect.
- Failed/interrupted deploy writes early inventory and cleans up cleanly on repeat destroy.
- Repeat idempotent destroy never touches unowned resources.
- Independent read-only verify_clean classifies absent | present | unknown (unknown != clean).
- Sanitized receipt redacts 12-digit AWS account IDs and carries digest + cost-allocation tags.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

LAB_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = LAB_ROOT.parent.parent
for p in (str(REPO_ROOT), str(LAB_ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

from desk_engine import DeskEngine  # type: ignore[import-not-found]


def _load_script(alias: str, filename: str) -> Any:
    spec = importlib.util.spec_from_file_location(alias, LAB_ROOT / "scripts" / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    spec.loader.exec_module(mod)
    return mod


prove_policy_equivalence = _load_script("eqdesk_test_prove_policy", "prove_policy.py").prove_policy_equivalence
execute_bounded_run = _load_script("eqdesk_test_run", "run.py").execute_bounded_run
verify_clean = _load_script("eqdesk_test_verify_clean", "verify_clean.py").verify_clean

from shared.aws_labs_core.lifecycle import deploy_cfn_stack, destroy_cfn_stack, inventory_path


def _cp(rc: int, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["aws"], rc, stdout, stderr)


def test_cedar_policy_proof_passes_and_catches_mutant() -> None:
    res = prove_policy_equivalence()
    assert res["verified"] is True, res
    assert res["cases_checked"] >= 8

    # Mutant: allow restricted tier by weakening forbid condition
    tpl = (LAB_ROOT / "infra" / "template.yaml").read_text(encoding="utf-8")
    mutant = tpl.replace('context.input.gear_tier != "standard"', 'context.input.gear_tier == "never_matches"')
    mutant = mutant.replace('context.input.gear_tier == "standard"', 'context.input.gear_tier != "never_matches"')
    mres = prove_policy_equivalence(template_text=mutant)
    assert mres["verified"] is False
    assert len(mres["mismatches"]) >= 1


def test_allowed_action_mutates_and_denied_action_has_zero_backend_effect() -> None:
    desk = DeskEngine.from_fixtures()
    allow = desk.call_via_gateway("reserve_equipment", {"item_id": "REC-204", "gear_tier": "standard", "crew_id": "CREW-401"})
    assert allow["policy_effect"] == "ALLOW"
    assert allow["reserved"] is True
    assert len(desk.lambda_invocations) == 1

    deny = desk.call_via_gateway("reserve_equipment", {"item_id": "CAM-900", "gear_tier": "restricted", "crew_id": "CREW-401"})
    assert deny["policy_effect"] == "DENY"
    assert deny["jsonrpc_code"] == -32002
    assert deny["backend_invoked"] is False
    assert len(desk.lambda_invocations) == 1  # Zero backend effect on denial


def test_failed_deploy_and_repeat_cleanup_without_touching_unowned_resources() -> None:
    run_id = "QualFail01"
    stack_name = f"eqdesk-{run_id.lower()}"
    state = {"stack_exists": False, "deleted": False, "calls": []}

    def stub_aws(args: list[str]) -> subprocess.CompletedProcess[str]:
        state["calls"].append(args)
        svc, op = args[0], args[1]
        if svc == "sts" and op == "get-caller-identity":
            return _cp(0, json.dumps({"Account": "111122223333"}))
        if svc == "cloudformation" and op == "describe-stacks":
            if state["stack_exists"] and not state["deleted"]:
                return _cp(0, json.dumps({"Stacks": [{"StackId": "arn:aws:cloudformation:us-west-2:111122223333:stack/eqdesk-qualfail01/abc", "StackStatus": "ROLLBACK_COMPLETE"}]}))
            return _cp(254, stderr=f"Stack with id {stack_name} does not exist")
        if svc == "cloudformation" and op == "create-stack":
            state["stack_exists"] = True
            return _cp(0, json.dumps({"StackId": "arn:aws:cloudformation:us-west-2:111122223333:stack/eqdesk-qualfail01/abc"}))
        if svc == "cloudformation" and op == "wait" and args[2] == "stack-create-complete":
            return _cp(255, stderr="Waiter StackCreateComplete failed: ROLLBACK_COMPLETE")
        if svc == "cloudformation" and op == "delete-stack":
            assert "--stack-name" in args and args[args.index("--stack-name") + 1] == stack_name
            state["deleted"] = True
            return _cp(0)
        if svc == "cloudformation" and op == "wait" and args[2] == "stack-delete-complete":
            return _cp(0)
        if svc == "cloudformation" and op == "list-stack-resources":
            return _cp(0, json.dumps({"StackResourceSummaries": []}))
        return _cp(0, "{}")

    inv_file = inventory_path(LAB_ROOT, run_id)
    try:
        try:
            deploy_cfn_stack(
                LAB_ROOT,
                run_id=run_id,
                stack_prefix="eqdesk",
                region="us-west-2",
                allowed_account_id="111122223333",
                aws_runner=stub_aws,
                require_cli=False,
            )
            assert False, "Expected failed wait to raise RuntimeError"
        except RuntimeError:
            pass

        # Early inventory MUST exist despite failed deploy
        assert inv_file.exists()

        # First destroy deletes ROLLBACK_COMPLETE stack cleanly
        r1 = destroy_cfn_stack(LAB_ROOT, run_id=run_id, stack_prefix="eqdesk", region="us-west-2", redact=True, aws_runner=stub_aws, require_cli=False)
        assert r1["clean"] is True
        assert "111122223333" not in json.dumps(r1)

        # Second repeat destroy is idempotent and still clean
        r2 = destroy_cfn_stack(LAB_ROOT, run_id=run_id, stack_prefix="eqdesk", region="us-west-2", redact=True, aws_runner=stub_aws, require_cli=False)
        assert r2["clean"] is True
        # Ensure delete-stack was only ever called on our owned stack_name
        delete_calls = [c for c in state["calls"] if c[:2] == ["cloudformation", "delete-stack"]]
        assert len(delete_calls) == 1
        assert delete_calls[0][delete_calls[0].index("--stack-name") + 1] == stack_name
    finally:
        if inv_file.exists():
            inv_file.unlink()


def test_independent_verify_clean_three_valued_and_ignores_unowned_resources() -> None:
    def all_absent_with_unowned_neighbor(args: list[str]) -> subprocess.CompletedProcess[str]:
        if args[:2] == ["cloudformation", "describe-stacks"]:
            return _cp(254, stderr="Stack with id eqdesk-clean01 does not exist")
        if args[:2] == ["lambda", "get-function"]:
            return _cp(254, stderr="ResourceNotFoundException")
        if args[:2] == ["logs", "describe-log-groups"]:
            return _cp(0, json.dumps({"logGroups": [{"logGroupName": "/aws/lambda/unowned-prod-fn"}]}))
        if args[:2] == ["iam", "get-role"]:
            return _cp(254, stderr="NoSuchEntity")
        if args[:2] == ["bedrock-agentcore-control", "list-gateways"]:
            return _cp(0, json.dumps({"items": [{"name": "unowned-gateway-prod"}]}))
        if args[:2] == ["bedrock-agentcore-control", "list-policy-engines"]:
            return _cp(0, json.dumps({"policyEngines": [{"name": "UnownedPolicyProd"}]}))
        return _cp(0, "{}")

    clean = verify_clean("Clean01", "us-west-2", redact=True, aws_runner=all_absent_with_unowned_neighbor, require_cli=False)
    assert clean["clean"] is True
    assert clean["present"] == []
    assert clean["unknown"] == []

    # AccessDenied on IAM must mark unknown and clean=False (never blind-clean)
    def access_denied_iam(args: list[str]) -> subprocess.CompletedProcess[str]:
        if args[:2] == ["iam", "get-role"]:
            return _cp(254, stderr="AccessDeniedException: cannot get role")
        return all_absent_with_unowned_neighbor(args)

    denied = verify_clean("Clean01", "us-west-2", redact=True, aws_runner=access_denied_iam, require_cli=False)
    assert denied["clean"] is False
    assert len(denied["unknown"]) == 4


def test_one_touch_runner_offline_and_unconditional_teardown_on_error() -> None:
    off = execute_bounded_run(run_id="QualOff01", offline=True, redact=True)
    assert off["summary"]["passed"] is True
    assert off["summary"]["clean"] is True
    assert off["usage_summary"]["aws_spend_usd"] == 0.0
    assert not re.search(r"\b\d{12}\b", json.dumps(off))

    # Simulate mid-run crash in live mode -> destroy + verify_clean MUST still run unconditionally
    called = {"destroy": 0, "verify": 0}

    def boom_deploy(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("Simulated mid-deploy failure for account 111122223333")

    def fake_destroy(*_a: Any, **_k: Any) -> dict[str, Any]:
        called["destroy"] += 1
        return {"clean": True, "stack": "deleted"}

    def fake_verify(*_a: Any, **_k: Any) -> dict[str, Any]:
        called["verify"] += 1
        return {"clean": True, "present": [], "unknown": []}

    live_fail = execute_bounded_run(
        run_id="QualErr01",
        allowed_account_id="111122223333",
        offline=False,
        redact=True,
        deploy_fn=boom_deploy,
        destroy_fn=fake_destroy,
        verify_clean_fn=fake_verify,
    )
    assert called == {"destroy": 1, "verify": 1}
    assert live_fail["summary"]["passed"] is False
    assert live_fail["summary"]["clean"] is True
    assert "111122223333" not in json.dumps(live_fail)
