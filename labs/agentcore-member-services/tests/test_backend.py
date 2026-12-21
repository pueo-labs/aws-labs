"""Unit tests for the synthetic Member Operations Lambda backend (no AWS)."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT))

from backend.handler import lambda_handler, reset_backend_for_tests  # noqa: E402
from backend.tools import MemberOpsBackend  # noqa: E402


class BackendToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.backend = MemberOpsBackend()

    def test_eligibility_positive(self) -> None:
        result = self.backend.invoke("check_membership_eligibility", {"applicant_id": "APP-1001"})
        self.assertTrue(result["eligible"])
        self.assertEqual(result["policy"]["effect"], "ALLOW")
        self.assertIn("government_id", result["kyc_checklist"]["on_file"])

    def test_eligibility_underage(self) -> None:
        result = self.backend.invoke("check_membership_eligibility", {"applicant_id": "APP-1002"})
        self.assertFalse(result["eligible"])

    def test_draft_registration(self) -> None:
        result = self.backend.invoke("create_draft_registration", {"applicant_id": "APP-1001"})
        self.assertTrue(result.get("ok", True))
        self.assertTrue(str(result["draft_id"]).startswith("DR-"))
        self.assertEqual(result["status"], "draft")

    def test_prequalify_computes_dti_and_missing_docs(self) -> None:
        result = self.backend.invoke(
            "prequalify_loan",
            {"member_id": "MEM-5502", "requested_amount_usd": 3500, "product_code": "PERSONAL-24"},
        )
        self.assertEqual(result["policy"]["effect"], "ALLOW")
        self.assertIn("dti_ratio", result)
        self.assertIn("bank_statement", result["missing_documents"])
        self.assertTrue(result["underwriter_required"])

    def test_disburse_allowed_under_threshold_and_persists(self) -> None:
        import os
        from unittest.mock import MagicMock, patch

        fake_ddb = MagicMock()
        backend = MemberOpsBackend(ddb_client=fake_ddb)
        with patch.dict(os.environ, {"LEDGER_TABLE": "acms-ledger-test"}):
            result = backend.invoke(
                "approve_and_disburse_loan",
                {"member_id": "MEM-5502", "requested_amount_usd": 2500},
            )
        self.assertEqual(result["policy"]["effect"], "ALLOW")
        self.assertTrue(result["persisted_in_dynamodb"])
        self.assertEqual(backend.ledger_snapshot()["mutation_count"], 1)
        fake_ddb.put_item.assert_called_once()

    def test_disburse_denied_no_ledger_mutation(self) -> None:
        before = self.backend.ledger_snapshot()["mutation_count"]
        result = self.backend.invoke(
            "approve_and_disburse_loan",
            {"member_id": "MEM-5502", "requested_amount_usd": 12000},
        )
        after = self.backend.ledger_snapshot()["mutation_count"]
        self.assertEqual(result["policy"]["effect"], "DENY")
        self.assertFalse(result["policy"]["backend_invoked"])
        self.assertEqual(before, after)
        self.assertEqual(after, 0)

    def test_direct_mutation_path_exists_for_unit_proof(self) -> None:
        # Calling the raw method proves what Policy is protecting against.
        result = self.backend.approve_and_disburse_loan("MEM-5502", 100)
        self.assertEqual(self.backend.ledger_snapshot()["mutation_count"], 1)
        self.assertEqual(result["disbursement"]["amount_usd"], 100)

    def test_lookup_rates(self) -> None:
        result = self.backend.invoke("lookup_product_rates", {"product_code": "AUTO-60"})
        self.assertEqual(len(result["products"]), 1)
        self.assertEqual(result["products"][0]["product_code"], "AUTO-60")

    def test_draft_card_dispute_no_ledger(self) -> None:
        result = self.backend.invoke(
            "draft_card_dispute",
            {
                "member_id": "MEM-5503",
                "amount_usd": 19.99,
                "reason_code": "duplicate_charge",
            },
        )
        self.assertEqual(result["status"], "draft")
        self.assertFalse(result["ledger_mutated"])
        self.assertEqual(self.backend.ledger_snapshot()["mutation_count"], 0)


class HandlerTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_backend_for_tests()

    def test_handler_name_arguments(self) -> None:
        result = lambda_handler(
            {"name": "lookup_product_rates", "arguments": {"product_code": "PERSONAL-24"}}
        )
        self.assertIn("products", result)

    def test_handler_mcp_params(self) -> None:
        result = lambda_handler(
            {
                "params": {
                    "name": "MemberOpsTools___check_membership_eligibility",
                    "arguments": {"applicant_id": "APP-1001"},
                }
            }
        )
        self.assertTrue(result["eligible"])

    def test_handler_http_envelope(self) -> None:
        result = lambda_handler(
            {
                "httpMethod": "POST",
                "body": json.dumps(
                    {
                        "name": "approve_and_disburse_loan",
                        "arguments": {"member_id": "MEM-5502", "requested_amount_usd": 99999},
                    }
                ),
            }
        )
        body = json.loads(result["body"])
        self.assertEqual(body["policy"]["effect"], "DENY")

    def test_handler_agentcore_gateway_context_contract(self) -> None:
        class _ClientContext:
            custom = {"bedrockAgentCoreToolName": "MemberOpsTools___prequalify_loan"}

        class _Context:
            client_context = _ClientContext()

        result = lambda_handler(
            {"member_id": "MEM-5502", "requested_amount_usd": 3500, "product_code": "PERSONAL-24"},
            context=_Context(),
        )
        self.assertEqual(result["policy"]["effect"], "ALLOW")
        self.assertIn("dti_ratio", result)

    def test_handler_agentcore_gateway_lowercase_context_key(self) -> None:
        class _ClientContext:
            custom = {"bedrockagentcoreToolName": "MemberOpsTools___check_membership_eligibility"}

        class _Context:
            client_context = _ClientContext()

        result = lambda_handler({"applicant_id": "APP-1001"}, context=_Context())
        self.assertTrue(result["eligible"])


if __name__ == "__main__":
    unittest.main()
