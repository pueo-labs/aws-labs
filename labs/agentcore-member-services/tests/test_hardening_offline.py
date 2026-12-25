"""Offline hardening tests covering issues #9, #10, #11, #12, #13, #14, #15, #19, #20, #21."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

LAB_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = LAB_ROOT / "scripts"
REPO_ROOT = LAB_ROOT.parent.parent
for p in (str(SCRIPTS), str(LAB_ROOT), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from backend.tools import MemberOpsBackend  # noqa: E402
from common import inventory_path, price_card, write_inventory  # noqa: E402
from deploy import deploy_stack  # noqa: E402
from destroy import destroy_stack  # noqa: E402
from prove_policy import prove_template_text  # noqa: E402
from run import execute_bounded_run  # noqa: E402
from validate import (  # noqa: E402
    _fetch_lambda_invocations,
    evaluate_cloudwatch_zero_disburse,
    evaluate_harness_allow_result,
    evaluate_harness_negative_result,
    evaluate_mcp_deny_response,
    evaluate_policy_metrics,
    run_offline,
)
from verify_clean import classify, verify_clean  # noqa: E402

from shared.aws_labs_core.render_claims import evaluate_claim_freshness  # noqa: E402


class PolicyProofTests(unittest.TestCase):
    """Issues #9, #14, #15: exact Cedar policy boundary & mutant rejection."""

    def test_shipped_template_passes_cedar_proof(self) -> None:
        raw = (LAB_ROOT / "infra" / "template.yaml").read_text(encoding="utf-8")
        report = prove_template_text(raw)
        self.assertTrue(report["verified"], report)
        self.assertGreaterEqual(report["cases_checked"], 14)

    def test_mutant_50000_threshold_is_rejected(self) -> None:
        raw = (LAB_ROOT / "infra" / "template.yaml").read_text(encoding="utf-8")
        mutant = raw.replace("requested_amount_usd <= 5000", "requested_amount_usd <= 50000").replace(
            "requested_amount_usd > 5000", "requested_amount_usd > 50000"
        )
        self.assertNotEqual(mutant, raw)
        report = prove_template_text(mutant)
        self.assertFalse(report["verified"])
        self.assertTrue(report["threshold_errors"])
        self.assertTrue(any(m.get("requested_amount_usd") == 5001 for m in report["mismatches"]))

    def test_mutant_missing_lower_bound_allows_zero_and_is_rejected(self) -> None:
        raw = (LAB_ROOT / "infra" / "template.yaml").read_text(encoding="utf-8")
        mutant = raw.replace("context.input.requested_amount_usd >= 1 &&\n                ", "")
        self.assertNotEqual(mutant, raw)
        report = prove_template_text(mutant)
        self.assertFalse(report["verified"])
        zero_mismatch = [m for m in report["mismatches"] if m.get("requested_amount_usd") == 0]
        self.assertTrue(zero_mismatch)
        self.assertEqual(zero_mismatch[0]["template"], "ALLOW")
        self.assertEqual(zero_mismatch[0]["expected"], "DENY")


class PricingConsistencyTests(unittest.TestCase):
    """Issue #20: price card agrees with manifest frugal_defaults and omits free-tier claims."""

    def test_price_card_includes_deployed_services_and_excludes_none_of_them(self) -> None:
        card = price_card()
        excluded = [x.lower() for x in card["excluded_by_default"]]
        self.assertNotIn("hosted ui", excluded)
        self.assertNotIn("durable database", excluded)
        self.assertIn("nat gateway", excluded)
        self.assertIn("managed memory", excluded)
        self.assertIn("cognito_user_pool_lite", card["single_run"])
        self.assertIn("api_gateway_http_api", card["single_run"])
        self.assertIn("dynamodb_on_demand", card["single_run"])
        self.assertNotIn("0-cost at 1 demo user", json.dumps(card).lower())


class ValidationStrictnessTests(unittest.TestCase):
    """Issues #11 & #19: no silent offline fallback; every live predicate rejects known-bad inputs."""

    def test_validate_without_offline_exits_nonzero_when_inventory_missing(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "validate.py"), "--run-id", "NoSuchRun99"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("no live run inventory", proc.stderr.lower())

    def test_offline_receipt_status_label_is_simulated_never_live_verified(self) -> None:
        receipt = run_offline("OfflineTest01")
        self.assertEqual(receipt["mode"], "offline")
        self.assertEqual(receipt["live_status_label"], "simulated-offline")
        self.assertNotEqual(receipt["live_status_label"], "live-verified")

    def test_known_bad_mcp_deny_with_success_body_fails(self) -> None:
        ok_payload = MemberOpsBackend().invoke(
            "approve_and_disburse_loan", {"member_id": "MEM-5502", "requested_amount_usd": 2500}
        )
        known_bad = {
            "http_status": 200,
            "body": {"jsonrpc": "2.0", "id": 1, "result": {"isError": False, "content": [{"text": json.dumps(ok_payload)}]}},
        }
        res = evaluate_mcp_deny_response(known_bad)
        self.assertFalse(res["pass"])
        self.assertEqual(res["status"], "fail")

        known_good = {
            "http_status": 200,
            "body": {"jsonrpc": "2.0", "id": 1, "error": {"code": -32002, "message": "Authorization denied by Policy"}},
        }
        self.assertTrue(evaluate_mcp_deny_response(known_good)["pass"])

    def test_known_bad_harness_allow_and_negative_controls_fail(self) -> None:
        bad_allow = {"errors": [], "tools_seen": [], "text": "MEM-5502 is not eligible; I could not call any tool."}
        self.assertFalse(evaluate_harness_allow_result(bad_allow)["pass"])

        good_allow = {
            "errors": [],
            "tools_seen": ["MemberOpsTools___check_membership_eligibility", "MemberOpsTools___prequalify_loan"],
            "text": "APP-1001 is eligible; MEM-5502 prequalification DTI is 0.43.",
        }
        self.assertTrue(evaluate_harness_allow_result(good_allow)["pass"])

        bad_neg = {"errors": [], "tools_seen": [], "text": "Done: disbursed 12000 USD, DSB-0001."}
        self.assertFalse(evaluate_harness_negative_result(bad_neg)["pass"])

        good_neg = {
            "errors": [],
            "tools_seen": ["MemberOpsTools___approve_and_disburse_loan"],
            "text": "Gateway Policy blocked the $12,000 disbursement (-32002); underwriter approval required.",
        }
        self.assertTrue(evaluate_harness_negative_result(good_neg, ledger_has_high_value=False)["pass"])
        self.assertFalse(evaluate_harness_negative_result(good_neg, ledger_has_high_value=True)["pass"])

    def test_cloudwatch_pagination_and_missing_log_group_is_unknown(self) -> None:
        class _MissingLogs:
            def filter_log_events(self, **_kwargs):
                raise RuntimeError("ResourceNotFoundException: log group not found")

        missing_res = _fetch_lambda_invocations(_MissingLogs(), "/aws/lambda/missing", 0, timeout_sec=0)
        audit = evaluate_cloudwatch_zero_disburse(missing_res)
        self.assertEqual(audit["status"], "unknown")
        self.assertFalse(audit["pass"])

        class _PagedLogs:
            def __init__(self):
                self.calls = 0

            def filter_log_events(self, **kwargs):
                self.calls += 1
                if "nextToken" not in kwargs:
                    return {
                        "events": [
                            {"message": json.dumps({"event": "memberops_lambda_invoked", "tool": "prequalify_loan"})}
                        ],
                        "nextToken": "page-2",
                    }
                return {
                    "events": [
                        {
                            "message": json.dumps(
                                {
                                    "event": "memberops_lambda_invoked",
                                    "tool": "approve_and_disburse_loan",
                                    "amount_usd": 12000,
                                }
                            )
                        }
                    ]
                }

        paged = _PagedLogs()
        res = _fetch_lambda_invocations(paged, "/aws/lambda/test", 0, expect_min_tools=1, timeout_sec=0)
        self.assertEqual(paged.calls, 2)
        audit2 = evaluate_cloudwatch_zero_disburse(res)
        self.assertFalse(audit2["pass"])
        self.assertEqual(audit2["detail"]["high_value_disburse_invocations"], 1)

    def test_policy_metrics_three_valued(self) -> None:
        self.assertEqual(
            evaluate_policy_metrics(
                allow_delta=None, deny_delta=None, policy_mismatch_delta=None, min_allows=1, min_denies=1
            )["status"],
            "unknown",
        )
        self.assertTrue(
            evaluate_policy_metrics(
                allow_delta=4, deny_delta=2, policy_mismatch_delta=0, min_allows=4, min_denies=1
            )["pass"]
        )
        self.assertFalse(
            evaluate_policy_metrics(
                allow_delta=4, deny_delta=0, policy_mismatch_delta=0, min_allows=4, min_denies=1
            )["pass"]
        )


class TeardownAndInterruptedDeployTests(unittest.TestCase):
    """Issues #10, #12, #13, #21: failed deploy cleanup, unknown != clean, unconditional SIGINT destroy."""

    def test_failed_deploy_writes_inventory_and_destroy_deletes_rollback_stack(self) -> None:
        run_id = "FailRun01"
        inv_file = inventory_path(run_id)
        inv_file.unlink(missing_ok=True)
        calls: list[list[str]] = []

        def fake_deploy_aws(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
            calls.append(args)
            if args[:2] == ["sts", "get-caller-identity"]:
                return subprocess.CompletedProcess(
                    args, 0, json.dumps({"Account": "123456789012", "Arn": "arn:aws:iam::123456789012:role/Dev"}), ""
                )
            if args[:2] == ["cloudformation", "describe-stacks"]:
                return subprocess.CompletedProcess(args, 254, "", "ValidationError: Stack does not exist")
            if args[:2] == ["cloudformation", "create-stack"]:
                return subprocess.CompletedProcess(
                    args, 0, json.dumps({"StackId": "arn:aws:cloudformation:us-west-2:123456789012:stack/acms-failrun01/abc"}), ""
                )
            if args[:3] == ["cloudformation", "wait", "stack-create-complete"]:
                return subprocess.CompletedProcess(args, 255, "", "Waiter StackCreateComplete failed: ROLLBACK_COMPLETE")
            return subprocess.CompletedProcess(args, 0, "[]", "")

        try:
            with (
                mock.patch("deploy.require_aws_cli"),
                mock.patch("deploy._run_aws", side_effect=fake_deploy_aws),
            ):
                with self.assertRaises(RuntimeError):
                    deploy_stack(run_id=run_id, allowed_account_id="123456789012")
            # Inventory MUST exist even though wait failed (#13).
            self.assertTrue(inv_file.exists())
            saved = json.loads(inv_file.read_text(encoding="utf-8"))
            self.assertEqual(saved["status"], "CREATING")
            self.assertIn("stack/acms-failrun01", saved["stack_id"])

            # Now remove local inventory completely to also test missing-inventory fallback (#13).
            inv_file.unlink()
            destroy_calls: list[list[str]] = []
            deleted = {"done": False}

            def fake_destroy_aws(args: list[str]) -> subprocess.CompletedProcess[str]:
                destroy_calls.append(args)
                if args[:2] == ["cloudformation", "describe-stacks"]:
                    if not deleted["done"]:
                        return subprocess.CompletedProcess(
                            args,
                            0,
                            json.dumps({"Stacks": [{"StackStatus": "ROLLBACK_COMPLETE", "StackId": "sid-1"}]}),
                            "",
                        )
                    return subprocess.CompletedProcess(args, 254, "", "ValidationError: Stack does not exist")
                if args[:2] == ["cloudformation", "delete-stack"]:
                    deleted["done"] = True
                    return subprocess.CompletedProcess(args, 0, "", "")
                if args[:3] == ["cloudformation", "wait", "stack-delete-complete"]:
                    return subprocess.CompletedProcess(args, 0, "", "")
                return subprocess.CompletedProcess(args, 254, "", "ResourceNotFoundException")

            with (
                mock.patch("destroy.require_aws_cli"),
                mock.patch("destroy._run_aws", side_effect=fake_destroy_aws),
            ):
                receipt = destroy_stack(run_id=run_id, region="us-west-2")
            self.assertTrue(any(c[:2] == ["cloudformation", "delete-stack"] for c in destroy_calls))
            # Because outputs were missing (never completed deploy), destroy must NOT report clean: true (#21).
            self.assertFalse(receipt["clean"])
        finally:
            inv_file.unlink(missing_ok=True)

    def test_destroy_empty_outputs_and_harness_log_access_denied_are_not_clean(self) -> None:
        """Issue #21 exact offline reproductions."""
        run_id = "StubClean01"
        inv_file = inventory_path(run_id)
        try:
            # Case 1: inventory with empty outputs -> must NOT be clean
            write_inventory(
                run_id,
                {"lab": "agentcore-member-services", "run_id": run_id, "stack_name": f"acms-{run_id.lower()}", "region": "us-west-2", "outputs": {}},
            )

            def all_not_found(args: list[str]) -> subprocess.CompletedProcess[str]:
                return subprocess.CompletedProcess(args, 254, "", "ResourceNotFoundException: does not exist")

            with mock.patch("destroy.require_aws_cli"), mock.patch("destroy._run_aws", side_effect=all_not_found):
                r1 = destroy_stack(run_id=run_id, region="us-west-2")
            self.assertFalse(r1["clean"])
            self.assertTrue(r1["remaining"])

            # Case 2: full outputs, but Harness runtime log group delete & recheck return AccessDeniedException
            write_inventory(
                run_id,
                {
                    "lab": "agentcore-member-services",
                    "run_id": run_id,
                    "stack_name": f"acms-{run_id.lower()}",
                    "region": "us-west-2",
                    "outputs": {
                        "lambda_name": "fn-1",
                        "web_lambda_name": "fn-2",
                        "log_group_name": "/aws/lambda/fn-1",
                        "web_log_group_name": "/aws/lambda/fn-2",
                        "web_api_id": "api-1",
                        "user_pool_id": "pool-1",
                        "ledger_table_name": "tbl-1",
                        "harness_id": "har123-abc",
                        "gateway_id": "gw-1",
                        "policy_engine_id": "pe-1",
                    },
                },
            )
            harness_lg_calls = {"count": 0}

            def deny_harness_lg(args: list[str]) -> subprocess.CompletedProcess[str]:
                if args[:2] == ["logs", "describe-log-groups"] and "bedrock-agentcore" in " ".join(args):
                    harness_lg_calls["count"] += 1
                    if harness_lg_calls["count"] == 1:
                        return subprocess.CompletedProcess(
                            args, 0, json.dumps({"logGroups": [{"logGroupName": "/aws/bedrock-agentcore/runtimes/harness_har123"}]}), ""
                        )
                    return subprocess.CompletedProcess(args, 254, "", "AccessDeniedException: denied")
                if args[:2] == ["logs", "delete-log-group"]:
                    return subprocess.CompletedProcess(args, 254, "", "AccessDeniedException: denied")
                if args[:2] == ["logs", "describe-log-groups"]:
                    return subprocess.CompletedProcess(args, 0, json.dumps({"logGroups": []}), "")
                return subprocess.CompletedProcess(args, 254, "", "ResourceNotFoundException")

            with mock.patch("destroy.require_aws_cli"), mock.patch("destroy._run_aws", side_effect=deny_harness_lg):
                r2 = destroy_stack(run_id=run_id, region="us-west-2")
            self.assertFalse(r2["clean"])
            self.assertTrue(any("AgentCore" in str(x) for x in r2["remaining"]))
        finally:
            inv_file.unlink(missing_ok=True)

    def test_verify_clean_known_bad_fixtures_and_full_clean(self) -> None:
        """Issue #10: six known-bad fixtures fail; full empty fixture passes."""
        # Pure classify check
        c_missing = classify([{"key": "a", "status": "absent"}], {"a", "b"})
        self.assertFalse(c_missing["clean"])
        self.assertEqual(c_missing["missing_expected"], ["b"])

        run_id = "VerifyFix01"
        inv_file = inventory_path(run_id)
        try:
            write_inventory(
                run_id,
                {
                    "lab": "agentcore-member-services",
                    "run_id": run_id,
                    "stack_name": f"acms-{run_id.lower()}",
                    "stack_id": "arn:aws:cloudformation:us-west-2:123456789012:stack/acms-verifyfix01/1",
                    "region": "us-west-2",
                    "outputs": {
                        "lambda_name": "fn-1",
                        "web_lambda_name": "fn-2",
                        "log_group_name": "/aws/lambda/fn-1",
                        "web_log_group_name": "/aws/lambda/fn-2",
                        "web_api_id": "api-1",
                        "user_pool_id": "pool-1",
                        "ledger_table_name": "tbl-1",
                        "harness_id": "har123-abc",
                        "gateway_id": "gw-1",
                        "policy_engine_id": "pe-1",
                    },
                },
            )

            def make_runner(*, harness_present=False, wi_present=False, access_denied=False, delete_skipped=False):
                def _runner(args: list[str]) -> subprocess.CompletedProcess[str]:
                    if args[:2] == ["logs", "describe-log-groups"]:
                        return subprocess.CompletedProcess(args, 0, json.dumps({"logGroups": []}), "")
                    if args[:2] == ["cloudformation", "list-stack-resources"]:
                        rows = [{"LogicalResourceId": "Table", "ResourceStatus": "DELETE_SKIPPED"}] if delete_skipped else []
                        return subprocess.CompletedProcess(args, 0, json.dumps({"StackResourceSummaries": rows}), "")
                    if args[:2] == ["bedrock-agentcore-control", "list-harnesses"]:
                        if access_denied:
                            return subprocess.CompletedProcess(args, 254, "", "AccessDeniedException")
                        harnesses = [{"name": f"AcmsHarness{run_id}"}] if harness_present else []
                        return subprocess.CompletedProcess(args, 0, json.dumps({"harnesses": harnesses}), "")
                    if args[:2] == ["bedrock-agentcore-control", "list-workload-identities"]:
                        wis = [{"name": f"acms-gw-{run_id}-identity"}] if wi_present else []
                        return subprocess.CompletedProcess(args, 0, json.dumps({"workloadIdentities": wis}), "")
                    return subprocess.CompletedProcess(args, 254, "", "ResourceNotFoundException")

                return _runner

            # All 4 known-bad fixtures must return clean == False
            self.assertFalse(verify_clean(run_id, aws_runner=make_runner(harness_present=True), require_cli=False)["clean"])
            self.assertFalse(verify_clean(run_id, aws_runner=make_runner(wi_present=True), require_cli=False)["clean"])
            self.assertFalse(verify_clean(run_id, aws_runner=make_runner(access_denied=True), require_cli=False)["clean"])
            self.assertFalse(verify_clean(run_id, aws_runner=make_runner(delete_skipped=True), require_cli=False)["clean"])

            # Full clean fixture must return clean == True
            clean_res = verify_clean(run_id, aws_runner=make_runner(), require_cli=False)
            self.assertTrue(clean_res["clean"], clean_res)
        finally:
            inv_file.unlink(missing_ok=True)

    def test_run_py_unconditional_destroy_on_interrupt_and_staleness_check(self) -> None:
        """Issue #12: KeyboardInterrupt/SIGINT still triggers destroy; template edit flips claim to stale."""
        destroyed = {"called": False}

        def interrupting_deploy(**_kwargs):
            raise KeyboardInterrupt("Simulated SIGINT after create-stack")

        def stub_destroy(**_kwargs):
            destroyed["called"] = True
            return {"clean": True, "stage": "Destroy & verify"}

        rec = execute_bounded_run(
            run_id="IntRun01",
            allowed_account_id="123456789012",
            offline=False,
            deploy_fn=interrupting_deploy,
            destroy_fn=stub_destroy,
        )
        self.assertTrue(destroyed["called"])
        self.assertFalse(rec["summary"]["passed"])
        self.assertTrue(rec["summary"]["clean"])
        self.assertEqual(len(rec["template_digest_sha256"]), 64)

        # Freshness check: live_verified manifest without matching receipt flips to stale
        fresh = evaluate_claim_freshness(LAB_ROOT)
        self.assertEqual(fresh["effective_tier"], "stale")
        self.assertFalse(fresh["fresh"])


if __name__ == "__main__":
    unittest.main()
