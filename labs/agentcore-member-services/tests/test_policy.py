"""Policy / fixture logic tests (offline Cedar intent)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT))

from backend.fixture_loader import ALLOWED_TOOLS, DENIED_TOOLS, tool_action_name  # noqa: E402
from backend.policy import (  # noqa: E402
    evaluate_tool_call,
    forbid_disburse_cedar,
    permit_auto_disburse_cedar,
    permit_safe_tools_cedar,
)


class PolicyTests(unittest.TestCase):
    def test_action_naming_uses_three_underscores(self) -> None:
        self.assertEqual(
            tool_action_name("prequalify_loan"),
            "MemberOpsTools___prequalify_loan",
        )

    def test_all_safe_tools_allowed(self) -> None:
        for name in ALLOWED_TOOLS:
            decision = evaluate_tool_call(name, {})
            self.assertEqual(decision.effect, "ALLOW", name)
            self.assertTrue(decision.backend_invoked)

    def test_disburse_threshold_allow_and_deny(self) -> None:
        allow_small = evaluate_tool_call(
            "approve_and_disburse_loan",
            {"requested_amount_usd": 2500},
        )
        self.assertEqual(allow_small.effect, "ALLOW")
        self.assertTrue(allow_small.backend_invoked)
        self.assertIn("<= 5000", allow_small.matched_rule)

        deny_large = evaluate_tool_call(
            "approve_and_disburse_loan",
            {"requested_amount_usd": 12000},
        )
        self.assertEqual(deny_large.effect, "DENY")
        self.assertFalse(deny_large.backend_invoked)
        self.assertIn("forbid", deny_large.matched_rule)
        self.assertIn("> 5000", deny_large.matched_rule)

    def test_unknown_tool_default_deny(self) -> None:
        decision = evaluate_tool_call("wire_transfer_offshore", {})
        self.assertEqual(decision.effect, "DENY")
        self.assertEqual(decision.matched_rule, "default-deny")

    def test_cedar_snippets_include_gateway_resource(self) -> None:
        arn = "arn:aws:bedrock-agentcore:us-west-2:123456789012:gateway/acms-gw-demo-abcdefghij"
        permit = permit_safe_tools_cedar(arn)
        auto = permit_auto_disburse_cedar(arn)
        forbid = forbid_disburse_cedar(arn)
        self.assertIn(arn, permit)
        self.assertIn(arn, auto)
        self.assertIn(arn, forbid)
        self.assertIn("MemberOpsTools___prequalify_loan", permit)
        self.assertIn("<= 5000", auto)
        self.assertIn("MemberOpsTools___approve_and_disburse_loan", forbid)
        self.assertIn("> 5000", forbid)
        self.assertNotIn("approve_and_disburse_loan", permit.split("action in")[1].split("]")[0])

    def test_denied_and_allowed_are_disjoint(self) -> None:
        self.assertTrue(ALLOWED_TOOLS.isdisjoint(DENIED_TOOLS))


if __name__ == "__main__":
    unittest.main()
