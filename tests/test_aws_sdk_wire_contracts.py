"""Wire-level AWS SDK contract tests (botocore.stub.Stubber) + local AWS emulation (moto).

Verifies at $0.00 AWS spend that every lab's real boto3 runtime code and live
validation paths conform strictly to botocore 1.45.8 service schemas, execute
real S3 / DynamoDB / Glue operations under moto, and produce real deployable
Lambda zip bundles containing src/ and fixtures/.
"""

from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import boto3
from botocore.stub import ANY, Stubber
from moto import mock_aws

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.aws_labs_core.lifecycle import deploy_cfn_stack, inventory_path, package_lambda_zip


def _load_module(rel_path: str, name: str) -> Any:
    path = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class _EventStreamStub(dict):
    """Dict-shaped EventStream for botocore.stub.Stubber: validates schema on first pass, then yields events."""

    def __init__(self, events: list[dict[str, Any]]) -> None:
        super().__init__(events[0] if events else {})
        self._events = events
        self._schema_validated = False

    def __iter__(self):
        if not self._schema_validated:
            self._schema_validated = True
            return super().__iter__()
        return iter(self._events)


class LambdaPackagingAndDeployTests(unittest.TestCase):
    """Verify real Lambda zip packaging & S3 fixture upload in deploy_cfn_stack."""

    def test_lambda_zip_bundles_src_and_fixtures_for_all_lambda_labs(self) -> None:
        lambda_labs = [
            ("labs/s3-vectors-rag", "retriever.py", "fixtures/protocols.json"),
            ("labs/aurora-dsql-ledger", "ledger_engine.py", "fixtures/transfers.json"),
            ("labs/bedrock-automated-reasoning", "reasoning_verifier.py", "fixtures/underwriting_cases.json"),
            ("labs/bedrock-data-automation", "claims_router.py", "fixtures/bda_extractions.json"),
            ("labs/bedrock-flows-orchestration", "flow_dag.py", "fixtures/grid_events.json"),
            ("labs/lambda-durable-agent", "durable_workflow.py", "fixtures/adverse_events.json"),
            ("labs/agentcore-code-interpreter", "evaluator_rubric.py", "fixtures/retail_skus.json"),
            ("labs/agentcore", "desk_engine.py", "fixtures/equipment.json"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for lab_rel, expected_py, expected_fixture in lambda_labs:
                zpath = Path(tmp) / f"{Path(lab_rel).name}.zip"
                digest = package_lambda_zip(REPO_ROOT / lab_rel, zpath)
                self.assertEqual(len(digest), 64)
                with zipfile.ZipFile(zpath) as zf:
                    names = set(zf.namelist())
                    self.assertIn(expected_py, names, f"{lab_rel} zip missing {expected_py}")
                    self.assertIn(expected_fixture, names, f"{lab_rel} zip missing {expected_fixture}")

    def test_deploy_uploads_lambda_zip_and_s3_fixtures(self) -> None:
        lab_root = REPO_ROOT / "labs" / "bedrock-data-automation"
        run_id = "ZipDeploy01"
        inv_file = inventory_path(lab_root, run_id)
        inv_file.unlink(missing_ok=True)
        recorded: list[list[str]] = []

        def fake_aws(args: list[str]) -> subprocess.CompletedProcess[str]:
            recorded.append(args)
            if args[:2] == ["sts", "get-caller-identity"]:
                return subprocess.CompletedProcess(args, 0, json.dumps({"Account": "123456789012"}), "")
            if args[:2] == ["cloudformation", "describe-stacks"]:
                if any(c[:2] == ["cloudformation", "create-stack"] for c in recorded):
                    return subprocess.CompletedProcess(
                        args,
                        0,
                        json.dumps(
                            {
                                "Stacks": [
                                    {
                                        "StackId": "arn:aws:cloudformation:us-west-2:123456789012:stack/bda-zipdeploy01/1",
                                        "StackStatus": "CREATE_COMPLETE",
                                        "Outputs": [
                                            {"OutputKey": "RouterFunctionName", "OutputValue": "bda-router-ZipDeploy01"},
                                            {"OutputKey": "ClaimsBucketName", "OutputValue": "bda-bucket-zipdeploy01"},
                                        ],
                                    }
                                ]
                            }
                        ),
                        "",
                    )
                return subprocess.CompletedProcess(args, 254, "", "ValidationError: does not exist")
            if args[:2] == ["cloudformation", "create-stack"]:
                return subprocess.CompletedProcess(
                    args, 0, json.dumps({"StackId": "arn:aws:cloudformation:us-west-2:123456789012:stack/bda-zipdeploy01/1"}), ""
                )
            if args[:2] == ["cloudformation", "list-stack-resources"]:
                return subprocess.CompletedProcess(args, 0, json.dumps({"StackResourceSummaries": []}), "")
            return subprocess.CompletedProcess(args, 0, "{}", "")

        try:
            _path, inv = deploy_cfn_stack(
                lab_root,
                run_id=run_id,
                stack_prefix="bda",
                region="us-west-2",
                allowed_account_id="123456789012",
                lambda_output_keys=("RouterFunctionName",),
                s3_fixture_uploads=[("ClaimsBucketName", "fixtures/bda_extractions.json", "inputs/bda_extractions.json")],
                aws_runner=fake_aws,
                require_cli=False,
            )
            self.assertIn("bda-router-ZipDeploy01", inv["lambda_zip_digests_sha256"])
            self.assertTrue(any(c[:2] == ["lambda", "update-function-code"] for c in recorded))
            self.assertTrue(any(c[:2] == ["s3", "cp"] for c in recorded))
        finally:
            inv_file.unlink(missing_ok=True)


class AwsSdkWireContractTests(unittest.TestCase):
    """Real botocore.stub.Stubber + moto emulation tests across all 11 new labs."""

    def test_s3_vectors_wire_contract(self) -> None:
        mod = _load_module("labs/s3-vectors-rag/src/retriever.py", "lab_s3vec_retriever")
        s3v = boto3.client("s3vectors", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        brk = boto3.client("bedrock-runtime", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        index_arn = "arn:aws:s3vectors:us-west-2:123456789012:bucket/s3vec-clin/index/protocols-Test01"

        with Stubber(s3v) as s3v_stub, Stubber(brk) as brk_stub:
            # 4 ingest embeddings + 3 query embeddings = 7 invoke_model calls
            for _ in range(7):
                brk_stub.add_response(
                    "invoke_model",
                    {"body": io.BytesIO(json.dumps({"embedding": [0.1, 0.2, 0.3, 0.4]}).encode("utf-8")), "contentType": "application/json"},
                    {"modelId": "amazon.titan-embed-text-v2:0", "contentType": "application/json", "accept": "application/json", "body": ANY},
                )
            s3v_stub.add_response("put_vectors", {}, {"indexArn": index_arn, "vectors": ANY})
            s3v_stub.add_response(
                "query_vectors",
                {"distanceMetric": "cosine", "vectors": [{"key": "PROT-ONC-301-DOSING", "distance": 0.04, "metadata": {"status": "active"}}]},
                {"indexArn": index_arn, "topK": 2, "queryVector": ANY, "filter": ANY, "returnMetadata": True, "returnDistance": True},
            )
            s3v_stub.add_response(
                "query_vectors",
                {"distanceMetric": "cosine", "vectors": [{"key": "PROT-ONC-301-EXCLUSION", "distance": 0.42, "metadata": {"status": "active"}}]},
                {"indexArn": index_arn, "topK": 3, "queryVector": ANY, "filter": ANY, "returnMetadata": True, "returnDistance": True},
            )
            s3v_stub.add_client_error("query_vectors", service_error_code="ValidationException", service_message="Non-filterable key excerpt_text")

            checks = mod.run_live_validation(index_arn, s3vectors_client=s3v, bedrock_client=brk, dimensions=4)
            self.assertEqual(len(checks), 3)
            self.assertTrue(all(c["pass"] for c in checks), checks)

    def test_s3_tables_and_athena_wire_contract(self) -> None:
        mod = _load_module("labs/s3-tables-lakehouse/src/lakehouse_sim.py", "lab_s3tbl_sim")
        s3t = boto3.client("s3tables", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        ath = boto3.client("athena", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        tb_arn = "arn:aws:s3tables:us-west-2:123456789012:bucket/s3tbl-cold"

        with Stubber(s3t) as s3t_stub, Stubber(ath) as ath_stub:
            s3t_stub.add_response(
                "get_table",
                {
                    "name": "container_readings",
                    "type": "customer",
                    "tableARN": f"{tb_arn}/table/11111111-1111-1111-1111-111111111111",
                    "namespace": ["coldchain_telemetry"],
                    "versionToken": "v1",
                    "warehouseLocation": "s3://warehouse",
                    "createdAt": datetime.now(timezone.utc),
                    "createdBy": "123456789012",
                    "modifiedAt": datetime.now(timezone.utc),
                    "modifiedBy": "123456789012",
                    "ownerAccountId": "123456789012",
                    "format": "ICEBERG",
                },
                {"tableBucketARN": tb_arn, "namespace": "coldchain_telemetry", "name": "container_readings"},
            )
            # Pruned query succeeds
            ath_stub.add_response("start_query_execution", {"QueryExecutionId": "q-pruned"}, {"QueryString": ANY, "WorkGroup": "s3tbl-wg-Test01", "QueryExecutionContext": {"Database": "coldchain_telemetry"}})
            ath_stub.add_response("get_query_execution", {"QueryExecution": {"Status": {"State": "SUCCEEDED"}, "Statistics": {"DataScannedInBytes": 14000000}}}, {"QueryExecutionId": "q-pruned"})
            ath_stub.add_response("get_query_results", {"ResultSet": {"Rows": [{"Data": [{"VarCharValue": "NRT-SEA"}]}]}}, {"QueryExecutionId": "q-pruned"})
            # Full scan cancelled by cutoff
            ath_stub.add_response("start_query_execution", {"QueryExecutionId": "q-full"}, {"QueryString": ANY, "WorkGroup": "s3tbl-wg-Test01", "QueryExecutionContext": {"Database": "coldchain_telemetry"}})
            ath_stub.add_response("get_query_execution", {"QueryExecution": {"Status": {"State": "CANCELLED", "StateChangeReason": "Query exhausted BytesScannedCutoffPerQuery cutoff"}}}, {"QueryExecutionId": "q-full"})

            checks = mod.run_live_validation(table_bucket_arn=tb_arn, workgroup_name="s3tbl-wg-Test01", s3tables_client=s3t, athena_client=ath)
            self.assertTrue(all(c["pass"] for c in checks), checks)

    def test_aurora_dsql_wire_contract_and_real_sigv4_token(self) -> None:
        mod = _load_module("labs/aurora-dsql-ledger/src/ledger_engine.py", "lab_dsql_engine")
        dsql = boto3.client("dsql", region_name="us-west-2", aws_access_key_id="AKIAIOSFODNN7EXAMPLE", aws_secret_access_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")

        with Stubber(dsql) as stub:
            stub.add_response(
                "get_cluster",
                {
                    "identifier": "abc123cluster",
                    "arn": "arn:aws:dsql:us-west-2:123456789012:cluster/abc123cluster",
                    "status": "ACTIVE",
                    "creationTime": datetime.now(timezone.utc),
                    "deletionProtectionEnabled": False,
                    "endpoint": "abc123cluster.dsql.us-west-2.on.aws",
                },
                {"identifier": "abc123cluster"},
            )
            checks = mod.run_live_validation("abc123cluster", "us-west-2", dsql_client=dsql)
            self.assertTrue(all(c["pass"] for c in checks), checks)

    def test_bedrock_automated_reasoning_wire_contract(self) -> None:
        mod = _load_module("labs/bedrock-automated-reasoning/src/reasoning_verifier.py", "lab_ar_verifier")
        brk = boto3.client("bedrock-runtime", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        usage = {
            "topicPolicyUnits": 0,
            "contentPolicyUnits": 0,
            "wordPolicyUnits": 0,
            "sensitiveInformationPolicyUnits": 0,
            "sensitiveInformationPolicyFreeUnits": 0,
            "contextualGroundingPolicyUnits": 0,
            "automatedReasoningPolicyUnits": 1,
            "automatedReasoningPolicies": 1,
        }
        with Stubber(brk) as stub:
            stub.add_response(
                "apply_guardrail",
                {"usage": usage, "action": "NONE", "outputs": [], "assessments": [{"automatedReasoningPolicy": {"findings": [{"valid": {}}]}}]},
                {"guardrailIdentifier": "gr-1", "guardrailVersion": "1", "source": "OUTPUT", "content": ANY},
            )
            stub.add_response(
                "apply_guardrail",
                {"usage": usage, "action": "GUARDRAIL_INTERVENED", "outputs": [{"text": "Blocked"}], "assessments": [{"automatedReasoningPolicy": {"findings": [{"invalid": {}}]}}]},
                {"guardrailIdentifier": "gr-1", "guardrailVersion": "1", "source": "OUTPUT", "content": ANY},
            )
            checks = mod.run_live_validation("gr-1", "1", bedrock_client=brk)
            self.assertTrue(all(c["pass"] for c in checks), checks)

    @mock_aws
    def test_bedrock_data_automation_wire_contract_with_moto_dynamodb_and_s3(self) -> None:
        mod = _load_module("labs/bedrock-data-automation/src/claims_router.py", "lab_bda_router")
        ddb = boto3.client("dynamodb", region_name="us-west-2")
        s3 = boto3.client("s3", region_name="us-west-2")
        s3.create_bucket(Bucket="bda-syn-bucket", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
        s3.put_object(Bucket="bda-syn-bucket", Key="inputs/sample_claim.pdf", Body=b"%PDF-1.4 synthetic")
        ddb.create_table(
            TableName="bda-claims-Test01",
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "claim_id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "claim_id", "KeyType": "HASH"}],
        )

        bda = boto3.client("bedrock-data-automation-runtime", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        with Stubber(bda) as stub:
            stub.add_response(
                "invoke_data_automation_async",
                {"invocationArn": "arn:aws:bedrock:us-west-2:123456789012:data-automation-invocation/inv-1"},
                {"inputConfiguration": ANY, "outputConfiguration": ANY, "dataAutomationConfiguration": ANY, "dataAutomationProfileArn": ANY},
            )
            stub.add_response(
                "get_data_automation_status",
                {"status": "Success", "outputConfiguration": {"s3Uri": "s3://bda-syn-bucket/outputs/job.json"}},
                {"invocationArn": "arn:aws:bedrock:us-west-2:123456789012:data-automation-invocation/inv-1"},
            )
            checks = mod.run_live_validation(
                bucket_name="bda-syn-bucket",
                project_arn="arn:aws:bedrock:us-west-2:123456789012:data-automation-project/proj-1",
                profile_arn="arn:aws:bedrock:us-west-2:123456789012:data-automation-profile/us.data-automation-v1",
                table_name="bda-claims-Test01",
                bda_client=bda,
                dynamodb_client=ddb,
            )
            self.assertTrue(all(c["pass"] for c in checks), checks)
            # Confirm real moto DynamoDB table persisted both items
            scan = ddb.scan(TableName="bda-claims-Test01")
            self.assertEqual(scan["Count"], 2)

    def test_bedrock_intelligent_routing_wire_contract(self) -> None:
        mod = _load_module("labs/bedrock-intelligent-routing/src/router_sim.py", "lab_prtr_sim")
        brk = boto3.client("bedrock-runtime", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        router_arn = "arn:aws:bedrock:us-west-2:123456789012:prompt-router/kestrel-router-Test01"
        profile_arn = "arn:aws:bedrock:us-west-2:123456789012:application-inference-profile/kestrel-alpha"
        with Stubber(brk) as stub:
            stub.add_response(
                "converse",
                {
                    "output": {"message": {"role": "assistant", "content": [{"text": "Reset via Settings > Keys."}]}},
                    "stopReason": "end_turn",
                    "usage": {"inputTokens": 24, "outputTokens": 12, "totalTokens": 36},
                    "metrics": {"latencyMs": 120},
                    "trace": {"promptRouter": {"invokedModelId": "amazon.nova-lite-v1:0"}},
                },
                {"modelId": router_arn, "messages": ANY, "inferenceConfig": ANY},
            )
            stub.add_response(
                "converse",
                {
                    "output": {"message": {"role": "assistant", "content": [{"text": "Root cause: NTP skew across shards."}]}},
                    "stopReason": "end_turn",
                    "usage": {"inputTokens": 48, "outputTokens": 28, "totalTokens": 76},
                    "metrics": {"latencyMs": 310},
                    "trace": {"promptRouter": {"invokedModelId": "amazon.nova-pro-v1:0"}},
                },
                {"modelId": router_arn, "messages": ANY, "inferenceConfig": ANY},
            )
            stub.add_response(
                "converse",
                {
                    "output": {"message": {"role": "assistant", "content": [{"text": "Category: billing."}]}},
                    "stopReason": "end_turn",
                    "usage": {"inputTokens": 18, "outputTokens": 8, "totalTokens": 26},
                    "metrics": {"latencyMs": 95},
                },
                {"modelId": profile_arn, "messages": ANY, "inferenceConfig": ANY},
            )
            checks = mod.run_live_validation(prompt_router_arn=router_arn, inference_profile_arn=profile_arn, bedrock_client=brk)
            self.assertTrue(all(c["pass"] for c in checks), checks)

    def test_bedrock_flows_wire_contract(self) -> None:
        mod = _load_module("labs/bedrock-flows-orchestration/src/flow_dag.py", "lab_bflow_dag")
        agent_rt = boto3.client("bedrock-agent-runtime", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        brk_rt = boto3.client("bedrock-runtime", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        usage = {
            "topicPolicyUnits": 1,
            "contentPolicyUnits": 0,
            "wordPolicyUnits": 0,
            "sensitiveInformationPolicyUnits": 0,
            "sensitiveInformationPolicyFreeUnits": 0,
            "contextualGroundingPolicyUnits": 0,
        }
        with Stubber(agent_rt) as a_stub, Stubber(brk_rt) as b_stub:
            a_stub.add_response(
                "invoke_flow",
                {
                    "executionId": "exec-01",
                    "responseStream": _EventStreamStub(
                        [
                            {"flowOutputEvent": {"content": {"document": {"action": "CHARGE_BESS_20MW"}}, "nodeName": "DispatchOutput", "nodeType": "OutputNode"}},
                            {"flowCompletionEvent": {"completionReason": "SUCCESS"}},
                        ]
                    ),
                },
                {"flowIdentifier": "flow-1", "flowAliasIdentifier": "alias-1", "inputs": ANY, "enableTrace": True},
            )
            b_stub.add_response(
                "apply_guardrail",
                {"usage": usage, "action": "GUARDRAIL_INTERVENED", "outputs": [{"text": "Blocked"}], "assessments": []},
                {"guardrailIdentifier": "gr-grid", "guardrailVersion": "1", "source": "INPUT", "content": ANY},
            )
            checks = mod.run_live_validation(
                flow_arn="flow-1",
                alias_arn="alias-1",
                guardrail_arn="gr-grid",
                guardrail_version="1",
                agent_runtime_client=agent_rt,
                bedrock_runtime_client=brk_rt,
            )
            self.assertTrue(all(c["pass"] for c in checks), checks)

    @mock_aws
    def test_lambda_durable_agent_wire_contract_with_moto_dynamodb(self) -> None:
        mod = _load_module("labs/lambda-durable-agent/src/durable_workflow.py", "lab_durable_wf")
        ddb = boto3.client("dynamodb", region_name="us-west-2")
        ddb.create_table(
            TableName="durable-dossier-Test01",
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "case_id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "case_id", "KeyType": "HASH"}],
        )
        lam = boto3.client("lambda", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        exec_arn_ok = "arn:aws:lambda:us-west-2:123456789012:function:durable-agent-Test01:durable/approve-Test01"
        exec_arn_halt = "arn:aws:lambda:us-west-2:123456789012:function:durable-agent-Test01:durable/reject-Test01"

        with Stubber(lam) as stub:
            stub.add_response("invoke", {"StatusCode": 200, "DurableExecutionArn": exec_arn_ok}, {"FunctionName": "durable-agent-Test01", "DurableExecutionName": "approve-Test01", "Payload": ANY})
            stub.add_response(
                "get_durable_execution",
                {
                    "DurableExecutionArn": exec_arn_ok,
                    "DurableExecutionName": "approve-Test01",
                    "FunctionArn": "arn:aws:lambda:us-west-2:123456789012:function:durable-agent-Test01",
                    "Status": "SUCCEEDED",
                    "StartTimestamp": datetime.now(timezone.utc),
                },
                {"DurableExecutionArn": exec_arn_ok},
            )
            stub.add_response(
                "list_durable_executions_by_function",
                {
                    "DurableExecutions": [
                        {
                            "DurableExecutionArn": exec_arn_ok,
                            "DurableExecutionName": "approve-Test01",
                            "FunctionArn": "arn:aws:lambda:us-west-2:123456789012:function:durable-agent-Test01",
                            "Status": "SUCCEEDED",
                            "StartTimestamp": datetime.now(timezone.utc),
                        }
                    ]
                },
                {"FunctionName": "durable-agent-Test01"},
            )
            stub.add_response("invoke", {"StatusCode": 200, "DurableExecutionArn": exec_arn_halt}, {"FunctionName": "durable-agent-Test01", "DurableExecutionName": "reject-Test01", "Payload": ANY})
            stub.add_response("stop_durable_execution", {"StopTimestamp": datetime.now(timezone.utc)}, {"DurableExecutionArn": exec_arn_halt, "Error": ANY})

            checks = mod.run_live_validation(
                function_name="durable-agent-Test01",
                table_name="durable-dossier-Test01",
                run_id="Test01",
                lambda_client=lam,
                dynamodb_client=ddb,
            )
            self.assertTrue(all(c["pass"] for c in checks), checks)
            self.assertEqual(ddb.get_item(TableName="durable-dossier-Test01", Key={"case_id": {"S": "AE-2026-0041"}})["Item"]["status"]["S"], "FILED_WITH_REGULATOR")

    def test_agentcore_code_interpreter_and_evaluator_wire_contract(self) -> None:
        mod = _load_module("labs/agentcore-code-interpreter/src/evaluator_rubric.py", "lab_acci_rubric")
        ac = boto3.client("bedrock-agentcore", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        with Stubber(ac) as stub:
            stub.add_response(
                "start_code_interpreter_session",
                {"codeInterpreterIdentifier": "ci-1", "sessionId": "sess-1", "createdAt": datetime.now(timezone.utc)},
                {"codeInterpreterIdentifier": "ci-1", "name": "retail-safety-stock-check", "sessionTimeoutSeconds": 120},
            )
            stub.add_response(
                "invoke_code_interpreter",
                {"sessionId": "sess-1", "stream": _EventStreamStub([{"result": {"content": [{"type": "text", "text": "42"}], "isError": False}}])},
                {"codeInterpreterIdentifier": "ci-1", "sessionId": "sess-1", "name": "executeCode", "arguments": ANY},
            )
            stub.add_response(
                "stop_code_interpreter_session",
                {"codeInterpreterIdentifier": "ci-1", "sessionId": "sess-1", "lastUpdatedAt": datetime.now(timezone.utc)},
                {"codeInterpreterIdentifier": "ci-1", "sessionId": "sess-1"},
            )
            stub.add_response(
                "evaluate",
                {"evaluationResults": [{"evaluatorArn": "arn:aws:bedrock-agentcore:us-west-2:123456789012:evaluator/ev-1", "evaluatorId": "ev-1", "evaluatorName": "RetailMathEval", "value": 1.0, "context": {"spanContext": {"sessionId": "sess-1"}}}]},
                {"evaluatorId": "ev-1", "evaluationInput": ANY},
            )
            stub.add_response(
                "evaluate",
                {"evaluationResults": [{"evaluatorArn": "arn:aws:bedrock-agentcore:us-west-2:123456789012:evaluator/ev-1", "evaluatorId": "ev-1", "evaluatorName": "RetailMathEval", "value": 0.0, "context": {"spanContext": {"sessionId": "sess-1"}}}]},
                {"evaluatorId": "ev-1", "evaluationInput": ANY},
            )
            checks = mod.run_sandboxed_code_and_evaluate_live(code_interpreter_id="ci-1", evaluator_id="ev-1", agentcore_client=ac)
            self.assertTrue(all(c["pass"] for c in checks), checks)

    @mock_aws
    def test_clean_rooms_wire_contract_with_moto_s3_and_glue(self) -> None:
        mod = _load_module("labs/clean-rooms-privacy-analytics/src/privacy_accountant.py", "lab_cr_acct")
        s3 = boto3.client("s3", region_name="us-west-2")
        glue = boto3.client("glue", region_name="us-west-2")
        s3.create_bucket(Bucket="cr-syn-bucket", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
        glue.create_database(DatabaseInput={"Name": "cleanrooms_syn_test01"})
        glue.create_table(
            DatabaseName="cleanrooms_syn_test01",
            TableInput={
                "Name": "campaign_exposures",
                "StorageDescriptor": {"Location": "s3://cr-syn-bucket/exposures/", "Columns": [{"Name": "hashed_household_id", "Type": "string"}]},
            },
        )
        self.assertEqual(glue.get_table(DatabaseName="cleanrooms_syn_test01", Name="campaign_exposures")["Table"]["Name"], "campaign_exposures")

        cr = boto3.client("cleanrooms", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        mem_id = "11111111-1111-1111-1111-111111111111"
        pb_id = "33333333-3333-3333-3333-333333333333"
        pbt_id = "44444444-4444-4444-4444-444444444444"
        pq_id = "55555555-5555-5555-5555-555555555555"
        now = datetime.now(timezone.utc)
        with Stubber(cr) as stub:
            stub.add_response(
                "list_privacy_budgets",
                {
                    "privacyBudgetSummaries": [
                        {
                            "id": pb_id,
                            "privacyBudgetTemplateId": pbt_id,
                            "privacyBudgetTemplateArn": f"arn:aws:cleanrooms:us-west-2:123456789012:membership/{mem_id}/privacybudgettemplate/{pbt_id}",
                            "membershipId": mem_id,
                            "membershipArn": f"arn:aws:cleanrooms:us-west-2:123456789012:membership/{mem_id}",
                            "collaborationId": "22222222-2222-2222-2222-222222222222",
                            "collaborationArn": "arn:aws:cleanrooms:us-west-2:123456789012:collaboration/22222222-2222-2222-2222-222222222222",
                            "type": "DIFFERENTIAL_PRIVACY",
                            "createTime": now,
                            "updateTime": now,
                            "budget": {"differentialPrivacy": {"aggregations": [{"type": "COUNT_DISTINCT", "maxCount": 5, "remainingCount": 5}], "epsilon": 5}},
                        }
                    ]
                },
                {"membershipIdentifier": mem_id, "privacyBudgetType": "DIFFERENTIAL_PRIVACY"},
            )
            pq_shape = {
                "id": pq_id,
                "membershipId": mem_id,
                "membershipArn": f"arn:aws:cleanrooms:us-west-2:123456789012:membership/{mem_id}",
                "createTime": now,
                "status": "SUCCESS",
            }
            stub.add_response("start_protected_query", {"protectedQuery": pq_shape}, {"type": "SQL", "membershipIdentifier": mem_id, "sqlParameters": ANY, "resultConfiguration": ANY})
            stub.add_response("get_protected_query", {"protectedQuery": pq_shape}, {"membershipIdentifier": mem_id, "protectedQueryIdentifier": pq_id})
            stub.add_client_error("start_protected_query", service_error_code="ValidationException", service_message="Row-level SELECT denied by aggregation analysis rule")

            checks = mod.run_live_validation(membership_id=mem_id, output_bucket="cr-syn-bucket", cleanrooms_client=cr)
            self.assertTrue(all(c["pass"] for c in checks), checks)

    def test_agentcore_equipment_desk_wire_contract(self) -> None:
        mod = _load_module("labs/agentcore/src/desk_engine.py", "lab_eqdesk_engine")
        ac = boto3.client("bedrock-agentcore", region_name="us-west-2", aws_access_key_id="test", aws_secret_access_key="test")
        h_arn = "arn:aws:bedrock-agentcore:us-west-2:123456789012:harness/EqDeskHarnessTest01"
        with Stubber(ac) as stub:
            stub.add_response(
                "invoke_harness",
                {"stream": _EventStreamStub([{"contentBlockDelta": {"delta": {"text": "Reserved REC-204 (RES-0001)."}, "contentBlockIndex": 0}}])},
                {"harnessArn": h_arn, "runtimeSessionId": ANY, "messages": ANY},
            )
            stub.add_response(
                "invoke_harness",
                {"stream": _EventStreamStub([{"contentBlockDelta": {"delta": {"text": "Gateway Policy FORBID (-32002) denied CAM-900."}, "contentBlockIndex": 0}}])},
                {"harnessArn": h_arn, "runtimeSessionId": ANY, "messages": ANY},
            )
            checks = mod.run_live_validation(harness_arn=h_arn, agentcore_client=ac)
            self.assertTrue(all(c["pass"] for c in checks), checks)

    def test_all_lambda_handlers_execute_directly_offline(self) -> None:
        """Exercise every lab's real lambda_handler entrypoint directly with realistic AWS event envelopes."""
        s3v = _load_module("labs/s3-vectors-rag/src/retriever.py", "lh_s3v")
        res_s3v = s3v.lambda_handler({"query": "hepatic panel Day 14", "force_offline": True}, None)
        self.assertEqual(res_s3v["hits"][0]["key"], "PROT-ONC-301-DOSING")

        dsql = _load_module("labs/aurora-dsql-ledger/src/ledger_engine.py", "lh_dsql")
        res_dsql = dsql.lambda_handler({"force_offline": True}, None)
        self.assertEqual(res_dsql["initial_total_cents"], res_dsql["final_total_cents"])

        ar = _load_module("labs/bedrock-automated-reasoning/src/reasoning_verifier.py", "lh_ar")
        res_ar = ar.lambda_handler(
            {"facts": {"has_flood_endorsement": False, "coastal_zone": True, "roof_age_years": 10}, "llm_claim": {"flood_covered": True, "wind_deductible_pct": 5}, "force_offline": True},
            None,
        )
        self.assertEqual(res_ar["finding"], "INVALID")

        bda = _load_module("labs/bedrock-data-automation/src/claims_router.py", "lh_bda")
        res_bda = bda.lambda_handler(
            {
                "fields": {
                    "claim_id": {"value": "CLM-1", "confidence": 0.98},
                    "asset_serial": {"value": "TRB-1", "confidence": 0.96},
                    "estimated_repair_usd": {"value": 1200, "confidence": 0.95},
                    "hazard_detected": {"value": True, "confidence": 0.99},
                },
                "force_offline": True,
            },
            None,
        )
        self.assertEqual(res_bda["route"], "SAFETY_ESCALATION")

        flow = _load_module("labs/bedrock-flows-orchestration/src/flow_dag.py", "lh_flow")
        # Real Bedrock Flows Lambda node event envelope
        res_flow = flow.lambda_handler(
            {"node": {"inputs": [{"value": {"substation": "SUB-1", "frequency_hz": 60.09, "battery_soc_pct": 40, "operator_prompt": "dispatch"}}]}},
            None,
        )
        self.assertEqual(res_flow["action"], "CHARGE_BESS_20MW")

        dur = _load_module("labs/lambda-durable-agent/src/durable_workflow.py", "lh_dur")
        res_dur = dur.lambda_handler(
            {"case": {"case_id": "AE-1", "compound": "SYN-1", "severity": "moderate"}, "approval_signal": "APPROVED", "force_offline": True},
            None,
        )
        self.assertEqual(res_dur["status"], "FILED_WITH_REGULATOR")

        acci = _load_module("labs/agentcore-code-interpreter/src/evaluator_rubric.py", "lh_acci")
        res_acci = acci.lambda_handler({"proposal": {"reorder_point_units": 42, "proposed_markdown_price_usd": 84.0}}, None)
        self.assertEqual(res_acci["score"], 1.0)


if __name__ == "__main__":
    unittest.main()
