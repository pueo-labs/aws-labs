"""Unit tests for the native AWS Web BFF Lambda handler (mocked boto3/HTTP)."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

LAB_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB_ROOT / "webapp"))

import web_handler  # noqa: E402


class _FakeCognito:
    def initiate_auth(self, **kwargs):
        if kwargs["AuthParameters"]["PASSWORD"] != "GoodPass123!":
            raise ClientError(
                {"Error": {"Code": "NotAuthorizedException", "Message": "Incorrect password"}},
                "InitiateAuth",
            )
        return {"AuthenticationResult": {"IdToken": "ey.fake.jwt", "ExpiresIn": 3600}}


class _FakeBedrock:
    def converse(self, **kwargs):
        return {
            "output": {"message": {"content": [{"text": "I have no live database access."}]}},
            "usage": {"inputTokens": 42, "outputTokens": 12},
            "metrics": {"latencyMs": 180},
            "stopReason": "end_turn",
        }


class _FakeAgentCore:
    def invoke_harness(self, **kwargs):
        return {
            "stream": [
                {"contentBlockStart": {"contentBlockIndex": 0, "start": {"toolUse": {"name": "MemberOpsTools___prequalify_loan"}}}},
                {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": "DTI is 0.4308."}}},
                {"messageStop": {"stopReason": "end_turn"}},
                {"metadata": {"usage": {"inputTokens": 200, "outputTokens": 30}, "metrics": {"latencyMs": 620}}},
            ]
        }


class _FakeLogs:
    def filter_log_events(self, **kwargs):
        return {
            "events": [
                {"timestamp": 1000, "message": json.dumps({"event": "memberops_lambda_invoked", "tool": "prequalify_loan"})},
                {"timestamp": 1001, "message": json.dumps({"event": "memberops_lambda_invoked", "tool": "approve_and_disburse_loan", "amount_usd": 2500})},
            ]
        }


class _FakeDynamoDB:
    def __init__(self):
        self.items = [
            {
                "pk": {"S": "RECORD"},
                "sk": {"S": "DSB#1#DSB-111"},
                "record_id": {"S": "DSB-111"},
                "record_type": {"S": "DISBURSEMENT"},
                "subject_id": {"S": "MEM-5502"},
                "amount_usd": {"N": "2500"},
                "status": {"S": "posted"},
                "summary": {"S": "Auto-approved loan disbursement"},
                "created_at": {"S": "2026-12-21T22:00:00Z"},
            }
        ]

    def scan(self, **kwargs):
        return {"Items": list(self.items)}

    def delete_item(self, **kwargs):
        self.items.clear()


class _FakeSession:
    def __init__(self):
        self.ddb = _FakeDynamoDB()

    def client(self, service_name: str, region_name: str = ""):
        return {
            "cognito-idp": _FakeCognito(),
            "bedrock-runtime": _FakeBedrock(),
            "bedrock-agentcore": _FakeAgentCore(),
            "logs": _FakeLogs(),
            "dynamodb": self.ddb,
        }[service_name]

    def get_credentials(self):
        creds = MagicMock()
        frozen = MagicMock(access_key="TESTACCESSKEY", secret_key="TESTSECRETKEY", token=None)
        creds.get_frozen_credentials.return_value = frozen
        return creds


class WebHandlerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._env_patch = patch.dict(
            os.environ,
            {
                "AWS_REGION": "us-west-2",
                "RUN_ID": "TestRun01",
                "MODEL_ID": "amazon.nova-lite-v1:0",
                "POLICY_MODE": "ENFORCE",
                "HARNESS_ARN": "arn:aws:bedrock-agentcore:us-west-2:000000000000:harness/H1",
                "HARNESS_ID": "H1",
                "GATEWAY_URL": "https://example.gateway.bedrock-agentcore.us-west-2.amazonaws.com",
                "GATEWAY_ID": "gw-1",
                "POLICY_ENGINE_ID": "pe-1",
                "TOOLS_LOG_GROUP": "/aws/lambda/acms-tools-TestRun01",
                "LEDGER_TABLE": "acms-ledger-TestRun01",
                "COGNITO_CLIENT_ID": "client-123",
            },
        )
        self._env_patch.start()
        self.sess = _FakeSession()

    def tearDown(self) -> None:
        self._env_patch.stop()

    def _ev(self, method: str, path: str, body: dict | None = None) -> dict:
        return {
            "requestContext": {"http": {"method": method, "path": path}},
            "body": json.dumps(body) if body is not None else "",
        }

    def test_get_root_serves_html(self) -> None:
        resp = web_handler.lambda_handler(self._ev("GET", "/"), session=self.sess)
        self.assertEqual(resp["statusCode"], 200)
        self.assertIn("text/html", resp["headers"]["Content-Type"])
        self.assertIn("Harborline Synthetic Credit Union", resp["body"])

    def test_auth_login_success_and_invalid(self) -> None:
        bad = web_handler.lambda_handler(
            self._ev("POST", "/auth/login", {"username": "demo-teller", "password": "wrong"}),
            session=self.sess,
        )
        self.assertEqual(bad["statusCode"], 401)

        ok = web_handler.lambda_handler(
            self._ev("POST", "/auth/login", {"username": "demo-teller", "password": "GoodPass123!"}),
            session=self.sess,
        )
        self.assertEqual(ok["statusCode"], 200)
        self.assertEqual(json.loads(ok["body"])["id_token"], "ey.fake.jwt")

    def test_api_status_returns_metadata(self) -> None:
        resp = web_handler.lambda_handler(self._ev("GET", "/api/status"), session=self.sess)
        self.assertEqual(resp["statusCode"], 200)
        data = json.loads(resp["body"])
        self.assertEqual(data["run_id"], "TestRun01")
        self.assertEqual(data["policy_mode"], "ENFORCE")
        self.assertIn("approve_and_disburse_loan", data["tools"])

    def test_model_only_and_bounds(self) -> None:
        too_long = web_handler.lambda_handler(
            self._ev("POST", "/api/model-only", {"prompt": "x" * 1001}),
            session=self.sess,
        )
        self.assertEqual(too_long["statusCode"], 400)

        ok = web_handler.lambda_handler(
            self._ev("POST", "/api/model-only", {"prompt": "Is APP-1001 eligible?"}),
            session=self.sess,
        )
        self.assertEqual(ok["statusCode"], 200)
        data = json.loads(ok["body"])
        self.assertEqual(data["mode"], "model_only")
        self.assertEqual(data["usage"]["inputTokens"], 42)

    def test_harness_stream_parsing(self) -> None:
        resp = web_handler.lambda_handler(
            self._ev("POST", "/api/harness", {"prompt": "Prequalify MEM-5502"}),
            session=self.sess,
        )
        self.assertEqual(resp["statusCode"], 200)
        data = json.loads(resp["body"])
        self.assertEqual(data["tools_seen"], ["MemberOpsTools___prequalify_loan"])
        self.assertIn("0.4308", data["text"])

    def test_mcp_tool_detects_policy_denial(self) -> None:
        class _FakeUrlResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(
                    {"jsonrpc": "2.0", "id": 1, "error": {"code": -32002, "message": "Tool Execution Denied"}}
                ).encode("utf-8")

        with patch("urllib.request.urlopen", return_value=_FakeUrlResp()):
            resp = web_handler.lambda_handler(
                self._ev("POST", "/api/mcp-tool", {"tool_name": "approve_and_disburse_loan", "arguments": {"member_id": "MEM-5502", "requested_amount_usd": 12000}}),
                session=self.sess,
            )
        self.assertEqual(resp["statusCode"], 200)
        data = json.loads(resp["body"])
        self.assertTrue(data["policy_denied"])

    def test_audit_logs_zero_disburse(self) -> None:
        resp = web_handler.lambda_handler(self._ev("GET", "/api/audit-logs"), session=self.sess)
        self.assertEqual(resp["statusCode"], 200)
        data = json.loads(resp["body"])
        self.assertEqual(data["total_invocations"], 2)
        self.assertEqual(data["auto_disburse_invocations"], 1)
        self.assertEqual(data["high_value_disburse_invocations"], 0)

    def test_ledger_get_and_reset(self) -> None:
        resp = web_handler.lambda_handler(self._ev("GET", "/api/ledger"), session=self.sess)
        self.assertEqual(resp["statusCode"], 200)
        data = json.loads(resp["body"])
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["disbursements_total_usd"], 2500.0)

        reset = web_handler.lambda_handler(self._ev("POST", "/api/ledger/reset", {}), session=self.sess)
        self.assertEqual(reset["statusCode"], 200)
        self.assertEqual(json.loads(reset["body"])["deleted_count"], 1)


if __name__ == "__main__":
    unittest.main()
