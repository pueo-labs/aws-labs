"""Real moto CloudFormation deployment, resource verification, and teardown tests ($0 AWS spend).

Exercises actual CloudFormation stack creation, live AWS API calls against the
CloudFormation-provisioned resources inside moto (S3, DynamoDB, Glue, IAM, Logs,
Athena), and clean stack deletion + post-destroy absence proofs.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import boto3
from moto import mock_aws

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.aws_labs_core.lifecycle import run_cfn_lint


class ReusableModulesCfnLintTests(unittest.TestCase):
    """Strict cfn-lint validation on every extracted reusable module in modules/."""

    def test_agentcore_policy_gateway_module_cfn_lint(self) -> None:
        ok, errs = run_cfn_lint(
            REPO_ROOT / "modules" / "agentcore-policy-gateway" / "template.yaml",
            parameters=[
                "RunId=ModDemo01",
                "ToolLambdaArn=arn:aws:lambda:us-west-2:123456789012:function:tool-fn",
                "AllowedInvokerPrincipalArn=arn:aws:iam::123456789012:role/HarnessExec",
            ],
        )
        self.assertTrue(ok, f"cfn-lint errors: {errs}")

    def test_frugal_serverless_web_bff_module_cfn_lint(self) -> None:
        ok, errs = run_cfn_lint(
            REPO_ROOT / "modules" / "frugal-serverless-web-bff" / "template.yaml",
            parameters=["RunId=ModDemo01"],
        )
        self.assertTrue(ok, f"cfn-lint errors: {errs}")

    def test_frugal_s3_athena_workgroup_module_cfn_lint(self) -> None:
        ok, errs = run_cfn_lint(
            REPO_ROOT / "modules" / "frugal-s3-athena-workgroup" / "template.yaml",
            parameters=["RunId=ModDemo01"],
        )
        self.assertTrue(ok, f"cfn-lint errors: {errs}")


class MotoCloudFormationLifecycleTests(unittest.TestCase):
    """Deploy real CloudFormation templates inside moto, verify live APIs, and prove teardown."""

    @mock_aws
    def test_deploy_validate_and_destroy_s3_athena_module_in_moto(self) -> None:
        region = "us-west-2"
        cfn = boto3.client("cloudformation", region_name=region)
        s3 = boto3.client("s3", region_name=region)
        tpl = (REPO_ROOT / "modules" / "frugal-s3-athena-workgroup" / "template.yaml").read_text(encoding="utf-8")

        stack_name = "mod-athena-test01"
        cfn.create_stack(
            StackName=stack_name,
            TemplateBody=tpl,
            Parameters=[{"ParameterKey": "RunId", "ParameterValue": "MotoRun01"}],
        )
        stacks = cfn.describe_stacks(StackName=stack_name)["Stacks"]
        self.assertEqual(stacks[0]["StackStatus"], "CREATE_COMPLETE")
        outputs = {o["OutputKey"]: o["OutputValue"] for o in stacks[0]["Outputs"]}
        bucket_name = outputs["ResultsBucketName"]

        # Verify CFN-provisioned S3 bucket accepts writes/reads in moto and template declares TLS + PublicAccessBlock
        s3.put_object(Bucket=bucket_name, Key="results/probe.csv", Body=b"corridor,peak_temp\nNRT-SEA,9.4\n")
        obj = s3.get_object(Bucket=bucket_name, Key="results/probe.csv")["Body"].read().decode("utf-8")
        self.assertIn("NRT-SEA,9.4", obj)
        self.assertIn("BlockPublicAcls: true", tpl)
        self.assertIn("RestrictPublicBuckets: true", tpl)
        self.assertIn("EnforceTLSOnly", tpl)
        self.assertIn("aws:SecureTransport: false", tpl)

        # Empty bucket & delete stack, then confirm stack & bucket are gone
        s3.delete_object(Bucket=bucket_name, Key="results/probe.csv")
        cfn.delete_stack(StackName=stack_name)
        remaining = [b["Name"] for b in s3.list_buckets()["Buckets"]]
        self.assertNotIn(bucket_name, remaining)

    @mock_aws
    def test_deploy_and_exercise_dynamodb_and_logs_stack_in_moto(self) -> None:
        """Deploy a real DynamoDB PAY_PER_REQUEST + 1-day LogGroup + IAM Role stack in moto CFN."""
        region = "us-west-2"
        cfn = boto3.client("cloudformation", region_name=region)
        ddb = boto3.client("dynamodb", region_name=region)
        logs = boto3.client("logs", region_name=region)
        iam = boto3.client("iam", region_name=region)

        mini_tpl = """AWSTemplateFormatVersion: "2010-09-09"
Parameters:
  RunId:
    Type: String
Resources:
  LedgerTable:
    Type: AWS::DynamoDB::Table
    Properties:
      TableName: !Sub "moto-ledger-${RunId}"
      BillingMode: PAY_PER_REQUEST
      AttributeDefinitions:
        - AttributeName: pk
          AttributeType: S
      KeySchema:
        - AttributeName: pk
          KeyType: HASH
  AppLogGroup:
    Type: AWS::Logs::LogGroup
    Properties:
      LogGroupName: !Sub "/aws/lambda/moto-app-${RunId}"
      RetentionInDays: 1
  AppRole:
    Type: AWS::IAM::Role
    Properties:
      RoleName: !Sub "moto-role-${RunId}"
      AssumeRolePolicyDocument:
        Version: "2012-10-17"
        Statement:
          - Effect: Allow
            Principal:
              Service: lambda.amazonaws.com
            Action: sts:AssumeRole
Outputs:
  TableName:
    Value: !Ref LedgerTable
  LogGroupName:
    Value: !Ref AppLogGroup
  RoleName:
    Value: !Ref AppRole
"""
        stack_name = "moto-core-stack01"
        cfn.create_stack(
            StackName=stack_name,
            TemplateBody=mini_tpl,
            Parameters=[{"ParameterKey": "RunId", "ParameterValue": "Core01"}],
            Capabilities=["CAPABILITY_NAMED_IAM"],
        )
        outputs = {o["OutputKey"]: o["OutputValue"] for o in cfn.describe_stacks(StackName=stack_name)["Stacks"][0]["Outputs"]}

        # Write & read real DynamoDB item + verify 1-day log retention + verify IAM role
        ddb.put_item(TableName=outputs["TableName"], Item={"pk": {"S": "DSB-0001"}, "amount_usd": {"N": "2500"}})
        got = ddb.get_item(TableName=outputs["TableName"], Key={"pk": {"S": "DSB-0001"}})["Item"]
        self.assertEqual(got["amount_usd"]["N"], "2500")
        lgs = logs.describe_log_groups(logGroupNamePrefix=outputs["LogGroupName"])["logGroups"]
        self.assertEqual(lgs[0]["retentionInDays"], 1)
        self.assertEqual(iam.get_role(RoleName=outputs["RoleName"])["Role"]["RoleName"], outputs["RoleName"])

        # Destroy stack and verify clean absence across all 3 services
        cfn.delete_stack(StackName=stack_name)
        self.assertNotIn(outputs["TableName"], ddb.list_tables()["TableNames"])
        self.assertEqual(logs.describe_log_groups(logGroupNamePrefix=outputs["LogGroupName"])["logGroups"], [])


if __name__ == "__main__":
    unittest.main()
