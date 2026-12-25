"""CloudFormation template structural validation (no AWS credentials)."""

from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

LAB_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = LAB_ROOT / "infra" / "template.yaml"

# Characters forbidden in docs/PR text also checked in template description prose.
FORBIDDEN_DASHES = ("\u2014", "\u2013")


class CfnLoader(yaml.SafeLoader):
    """Accept CloudFormation YAML short-form intrinsics as opaque nodes."""


def _cfn_multi(loader: yaml.Loader, tag_suffix: str, node: yaml.Node):
    key = "Ref" if tag_suffix == "Ref" else tag_suffix
    if isinstance(node, yaml.ScalarNode):
        return {key: loader.construct_scalar(node)}
    if isinstance(node, yaml.SequenceNode):
        return {key: loader.construct_sequence(node, deep=True)}
    if isinstance(node, yaml.MappingNode):
        return {key: loader.construct_mapping(node, deep=True)}
    return {key: None}


# Register common CFN tags (!Ref, !Sub, !GetAtt, !Equals, ...)
CfnLoader.add_multi_constructor("!", _cfn_multi)


def load_cfn_yaml(text: str):
    return yaml.load(text, Loader=CfnLoader)


class TemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw = TEMPLATE.read_text(encoding="utf-8")
        cls.doc = load_cfn_yaml(cls.raw)

    def test_template_parses(self) -> None:
        self.assertEqual(self.doc["AWSTemplateFormatVersion"], "2010-09-09")
        self.assertIn("Resources", self.doc)
        self.assertIn("Parameters", self.doc)

    def test_no_em_or_en_dashes(self) -> None:
        for ch in FORBIDDEN_DASHES:
            self.assertNotIn(ch, self.raw)

    def test_sandbox_guard_parameter(self) -> None:
        confirm = self.doc["Parameters"]["SandboxConfirm"]
        self.assertEqual(confirm["AllowedValues"], ["yes-sandbox"])

    def test_required_agentcore_resource_types(self) -> None:
        types = {r["Type"] for r in self.doc["Resources"].values()}
        expected = {
            "AWS::BedrockAgentCore::Gateway",
            "AWS::BedrockAgentCore::GatewayTarget",
            "AWS::BedrockAgentCore::PolicyEngine",
            "AWS::BedrockAgentCore::Policy",
            "AWS::BedrockAgentCore::Harness",
            "AWS::BedrockAgentCore::ResourcePolicy",
            "AWS::DynamoDB::Table",
            "AWS::ApiGatewayV2::Api",
            "AWS::ApiGatewayV2::Authorizer",
            "AWS::ApiGatewayV2::Stage",
            "AWS::Cognito::UserPool",
            "AWS::Cognito::UserPoolClient",
            "AWS::Lambda::Function",
            "AWS::Logs::LogGroup",
            "AWS::IAM::Role",
        }
        self.assertTrue(expected.issubset(types))

    def test_run_id_alphanumeric_for_gateway_and_harness(self) -> None:
        pattern = self.doc["Parameters"]["RunId"]["AllowedPattern"]
        self.assertNotIn("_", pattern)
        self.assertTrue(re.match(pattern, "LiveVerify01"))
        self.assertFalse(re.match(pattern, "bad_id"))
        self.assertFalse(re.match(pattern, "bad-id"))

    def test_gateway_role_has_policy_eval_permissions(self) -> None:
        policies = self.doc["Resources"]["GatewayRole"]["Properties"]["Policies"]
        actions = {
            act
            for pol in policies
            for stmt in pol["PolicyDocument"]["Statement"]
            for act in stmt["Action"]
        }
        self.assertTrue(
            {
                "bedrock-agentcore:AuthorizeAction",
                "bedrock-agentcore:PartiallyAuthorizeActions",
                "bedrock-agentcore:GetPolicyEngine",
            }.issubset(actions)
        )

    def test_harness_gateway_outbound_auth_iam(self) -> None:
        gw_cfg = self.doc["Resources"]["MemberOpsHarness"]["Properties"]["Tools"][0]["Config"][
            "AgentCoreGateway"
        ]
        self.assertIn("AwsIam", gw_cfg["OutboundAuth"])

    def test_policy_depends_on_gateway_target(self) -> None:
        for pname in ("PermitSafeToolsPolicy", "PermitAutoDisbursePolicy", "ForbidDisbursePolicy"):
            deps = self.doc["Resources"][pname].get("DependsOn", [])
            self.assertIn("MemberOpsGatewayTarget", deps)
        harness_deps = self.doc["Resources"]["MemberOpsHarness"].get("DependsOn", [])
        self.assertIn("PermitSafeToolsPolicy", harness_deps)
        self.assertIn("PermitAutoDisbursePolicy", harness_deps)
        self.assertIn("ForbidDisbursePolicy", harness_deps)

    def test_dynamodb_pay_per_request_and_integer_disburse_schema(self) -> None:
        ddb = self.doc["Resources"]["MemberOpsLedgerTable"]["Properties"]
        self.assertEqual(ddb["BillingMode"], "PAY_PER_REQUEST")
        tools = self.doc["Resources"]["MemberOpsGatewayTarget"]["Properties"]["TargetConfiguration"][
            "Mcp"
        ]["Lambda"]["ToolSchema"]["InlinePayload"]
        disburse = next(t for t in tools if t["Name"] == "approve_and_disburse_loan")
        self.assertEqual(
            disburse["InputSchema"]["Properties"]["requested_amount_usd"]["Type"],
            "integer",
        )

    def test_policy_engine_enforce_default(self) -> None:
        self.assertEqual(
            self.doc["Parameters"]["PolicyEnforcementMode"]["Default"],
            "ENFORCE",
        )
        gateway = self.doc["Resources"]["MemberOpsGateway"]["Properties"]
        self.assertEqual(
            gateway["PolicyEngineConfiguration"]["Mode"]["Ref"],
            "PolicyEnforcementMode",
        )

    def test_cedar_actions_and_forbid(self) -> None:
        permit = self.doc["Resources"]["PermitSafeToolsPolicy"]["Properties"]["Definition"]["Cedar"][
            "Statement"
        ]
        permit_auto = self.doc["Resources"]["PermitAutoDisbursePolicy"]["Properties"]["Definition"][
            "Cedar"
        ]["Statement"]
        forbid = self.doc["Resources"]["ForbidDisbursePolicy"]["Properties"]["Definition"]["Cedar"][
            "Statement"
        ]
        # !Sub list form becomes {"Sub": [template, {GatewayArn: ...}]}
        def sub_text(node):
            if isinstance(node, dict) and "Sub" in node:
                body = node["Sub"]
                return body[0] if isinstance(body, list) else str(body)
            if isinstance(node, list):
                return node[0]
            return str(node)

        permit_text = sub_text(permit)
        permit_auto_text = sub_text(permit_auto)
        forbid_text = sub_text(forbid)
        for tool in (
            "check_membership_eligibility",
            "create_draft_registration",
            "prequalify_loan",
            "lookup_product_rates",
            "draft_card_dispute",
        ):
            self.assertIn(f'MemberOpsTools___{tool}', permit_text)
        self.assertIn("approve_and_disburse_loan", permit_auto_text)
        # Anchored numeric threshold checks (#14, #15) so <= 50000 never passes.
        self.assertEqual(
            [int(m) for m in re.findall(r"requested_amount_usd\s*>=\s*(\d+)\b", permit_auto_text)],
            [1],
        )
        self.assertEqual(
            [int(m) for m in re.findall(r"requested_amount_usd\s*<=\s*(\d+)\b", permit_auto_text)],
            [5000],
        )
        self.assertIn("approve_and_disburse_loan", forbid_text)
        self.assertIn("forbid(", forbid_text)
        self.assertEqual(
            [int(m) for m in re.findall(r"requested_amount_usd\s*>\s*(\d+)\b", forbid_text)],
            [5000],
        )
        self.assertNotIn("approve_and_disburse_loan", permit_text)
        self.assertEqual(
            self.doc["Resources"]["DemoUserPool"]["Properties"].get("UserPoolTier"),
            "LITE",
        )

    def test_memory_disabled(self) -> None:
        harness = self.doc["Resources"]["MemberOpsHarness"]["Properties"]
        self.assertIn("Disabled", harness["Memory"])

    def test_no_nat_vpc_config(self) -> None:
        # Frugal default: do not declare VPC/NAT on harness environment.
        harness = self.doc["Resources"]["MemberOpsHarness"]["Properties"]
        self.assertNotIn("Environment", harness)

    def test_separate_iam_roles(self) -> None:
        for name in (
            "CallerRole",
            "HarnessExecutionRole",
            "GatewayRole",
            "LambdaExecutionRole",
            "WebAppExecutionRole",
        ):
            self.assertEqual(self.doc["Resources"][name]["Type"], "AWS::IAM::Role")

    def test_api_routes_require_cognito_jwt_and_stage_throttled(self) -> None:
        for route_id in (
            "RouteApiStatus",
            "RouteApiModelOnly",
            "RouteApiHarness",
            "RouteApiMcp",
            "RouteApiAuditLogs",
            "RouteApiLedger",
            "RouteApiLedgerReset",
        ):
            props = self.doc["Resources"][route_id]["Properties"]
            self.assertEqual(props["AuthorizationType"], "JWT")
        stage = self.doc["Resources"]["WebHttpApiStage"]["Properties"]["DefaultRouteSettings"]
        self.assertLessEqual(stage["ThrottlingRateLimit"], 5)
        self.assertLessEqual(stage["ThrottlingBurstLimit"], 10)
        pool = self.doc["Resources"]["DemoUserPool"]["Properties"]
        self.assertTrue(pool["AdminCreateUserConfig"]["AllowAdminCreateUserOnly"])
        web_actions = {
            act
            for pol in self.doc["Resources"]["WebAppExecutionRole"]["Properties"]["Policies"]
            for stmt in pol["PolicyDocument"]["Statement"]
            for act in stmt["Action"]
        }
        self.assertTrue(
            {"bedrock-agentcore:InvokeHarness", "bedrock-agentcore:InvokeAgentRuntime"}.issubset(
                web_actions
            )
        )

    def test_gateway_target_lists_all_tools(self) -> None:
        tools = self.doc["Resources"]["MemberOpsGatewayTarget"]["Properties"]["TargetConfiguration"][
            "Mcp"
        ]["Lambda"]["ToolSchema"]["InlinePayload"]
        names = {t["Name"] for t in tools}
        self.assertIn("approve_and_disburse_loan", names)
        self.assertEqual(len(names), 6)

    def test_credential_provider_gateway_iam(self) -> None:
        creds = self.doc["Resources"]["MemberOpsGatewayTarget"]["Properties"][
            "CredentialProviderConfigurations"
        ]
        self.assertEqual(creds[0]["CredentialProviderType"], "GATEWAY_IAM_ROLE")

    def test_harness_pins_gateway_allowed_tools_only(self) -> None:
        harness_props = self.doc["Resources"]["MemberOpsHarness"]["Properties"]
        allowed = harness_props.get("AllowedTools")
        self.assertEqual(allowed, ["@member_ops_gateway"])
        self.assertNotIn("*", allowed)
        for builtin in ("shell", "read", "write", "edit"):
            self.assertNotIn(builtin, allowed)

    def test_iam_least_privilege_scoping(self) -> None:
        params = self.doc["Parameters"]
        self.assertIn("CallerPrincipalArn", params)
        caller_assume = self.doc["Resources"]["CallerRole"]["Properties"][
            "AssumeRolePolicyDocument"
        ]["Statement"]
        aws_principal = caller_assume[0]["Principal"]["AWS"]
        self.assertEqual(aws_principal, {"Ref": "CallerPrincipalArn"})
        caller_stmts = {
            s["Sid"]: s
            for p in self.doc["Resources"]["CallerRole"]["Properties"]["Policies"]
            for s in p["PolicyDocument"]["Statement"]
        }
        self.assertNotEqual(caller_stmts["InvokeHarness"]["Resource"], "*")
        self.assertNotEqual(caller_stmts["InvokeGatewayForDirectToolTests"]["Resource"], "*")

        harness_stmts = {
            s["Sid"]: s
            for p in self.doc["Resources"]["HarnessExecutionRole"]["Properties"]["Policies"]
            for s in p["PolicyDocument"]["Statement"]
        }
        runtime_res = harness_stmts["RuntimeSelf"]["Resource"]
        self.assertNotEqual(runtime_res, "*")
        self.assertIsInstance(runtime_res, list)
        for entry in runtime_res:
            self.assertIn("AcmsHarness", str(entry))

        web_stmts = {
            s["Sid"]: s
            for p in self.doc["Resources"]["WebAppExecutionRole"]["Properties"]["Policies"]
            for s in p["PolicyDocument"]["Statement"]
        }
        web_res = web_stmts["InvokeLabHarness"]["Resource"]
        self.assertEqual(web_res, [{"GetAtt": "MemberOpsHarness.Arn"}])

    def test_cfn_lint_strict_with_parameters(self) -> None:
        """Run venv cfn-lint with --parameters, zero E3001/E3006 exemptions, and W1031 enforced (#18)."""
        import os
        import tempfile

        params = [
            "--regions",
            "us-west-2",
            "--parameters",
            "RunId=Demo01",
            "SandboxConfirm=yes-sandbox",
            "CallerPrincipalArn=arn:aws:iam::123456789012:role/SandboxOperator",
        ]
        cfn_entry = [sys.executable, "-c", "import sys; from cfnlint.runner import main; sys.exit(main())"]
        cmd = [*cfn_entry, str(TEMPLATE), *params]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if "No module named 'cfnlint'" in proc.stderr:
            if os.environ.get("CI"):
                self.fail("cfn-lint is required in CI")
            self.skipTest("cfn-lint not installed")
            return

        combined = proc.stdout + "\n" + proc.stderr
        hard_errors = [
            line for line in combined.splitlines() if re.search(r"\b(E\d{4}|W1031)\b", line)
        ]
        if hard_errors:
            self.fail("cfn-lint errors/W1031:\n" + "\n".join(hard_errors))

        # Known-bad mutant (#18): hyphenated HarnessName must trigger W1031 when parameters are passed.
        mutant = self.raw.replace('HarnessName: !Sub "AcmsHarness${RunId}"', 'HarnessName: !Sub "Acms-Harness-${RunId}"')
        self.assertNotEqual(mutant, self.raw)
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as tmp:
            tmp.write(mutant)
            mutant_path = Path(tmp.name)
        try:
            m_proc = subprocess.run(
                [*cfn_entry, str(mutant_path), *params],
                capture_output=True,
                text=True,
                check=False,
            )
            m_combined = m_proc.stdout + "\n" + m_proc.stderr
            self.assertRegex(m_combined, r"\bW1031\b", "Mutant with hyphenated HarnessName must trigger W1031")
        finally:
            mutant_path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
