---
name: aws-cfn-schema-architect
description: >-
  Authors and audits least-privilege, frugal AWS CloudFormation templates using
  exact bundled cfn-lint provider schemas and parameter-resolved validation.
  Use when creating or modifying infra/template.yaml, adding new AWS resource
  types, fixing cfn-lint warnings, or reviewing IAM and sandbox guards.
---

# AWS CloudFormation Schema Architect

Use this skill to guarantee every template in `labs/<slug>/infra/template.yaml` is schema-authentic, least-privilege, parameter-validated, and frugal.

## Workflow

1. **Inspect exact CloudFormation schemas before writing YAML:**
   Never guess property names, nested shapes, or `Fn::GetAtt` return values:
   ```bash
   python tools/aws_research.py cfn-schema AWS::S3Vectors::Index --region us-west-2
   python tools/aws_research.py cfn-schema AWS::Bedrock::AutomatedReasoningPolicy --full
   ```

2. **Enforce mandatory `aws-labs` template guards:**
   - `Parameters.RunId`: alphanumeric pattern `^[A-Za-z][A-Za-z0-9]{2,23}$` (safe across services that forbid hyphens or underscores).
   - `Parameters.SandboxConfirm`: `AllowedValues: ["yes-sandbox"]` paired with `Conditions.IsSandboxConfirmed`.
   - `Parameters.RegionPin`: pinned region list (`us-west-2`, `us-east-1`).
   - `Metadata`: `LabSlug`, `LabVersion`, `PriceSnapshotDate`, `EvidenceTier`.
   - **Zero** `AWS::EC2::NatGateway`, **zero** provisioned capacity, **1-day** CloudWatch LogGroup retention, and `PAY_PER_REQUEST` for DynamoDB.
   - **Separate least-privilege IAM roles** per actor (never `Resource: "*"` where a resource ARN is known; never trust account root in `CallerRole`).
   - **No em-dashes or en-dashes** in template descriptions or comments.

3. **Validate strictly with `cfn-lint` and resolved parameters:**
   ```bash
   python -m cfnlint labs/<slug>/infra/template.yaml \
     --regions us-west-2 \
     --parameters RunId=Demo01 SandboxConfirm=yes-sandbox
   ```
   - Do **not** exempt `E3001` or `E3006`.
   - Treat `W1031` (pattern mismatch on `!Sub`-resolved resource names) as a hard failure.
   - Add a negative unit test (known-bad mutant) proving the template test rejects violations.
