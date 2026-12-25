---
name: aws-cfn-schema-architect
description: >-
  Authors, validates, and hardens schema-authentic, least-privilege AWS
  CloudFormation templates verified against bundled cfn-lint provider schemas,
  14-rule WAF Policy-as-Code, and formal Cedar proofs. Use when creating or
  editing infra/template.yaml, resolving cfn-lint errors/W1031 warnings, or
  fixing IAM and S3/Lambda WAF findings. Do not use for cost modeling alone
  (use aws-frugal-pricing-auditor) or full 6-pillar design trade-offs (use
  aws-well-architected-architect).
---

# AWS CloudFormation Schema Architect

Guarantee every template in `labs/<slug>/infra/template.yaml` and `modules/<name>/template.yaml` is schema-exact, parameter-validated, least-privilege, and 14-rule WAF compliant.

## Deterministic Workflow ($0.00 AWS Spend)

1. **Inspect exact CloudFormation schemas before writing YAML:**
   ```bash
   python tools/aws_research.py cfn-schema AWS::S3Vectors::Index --region us-west-2
   python tools/aws_research.py cfn-schema AWS::BedrockAgentCore::Runtime --full
   ```
2. **Validate with venv `cfn-lint` (`cfnlint.runner.main`) and resolved parameters:**
   Never run `python -m cfnlint` (it lacks `__main__`). Always invoke:
   ```bash
   python -c "import sys; from cfnlint.runner import main; sys.exit(main())" \
     labs/<slug>/infra/template.yaml --regions us-west-2 \
     --parameters RunId=Demo01 BucketSuffix=demo01 SandboxConfirm=yes-sandbox
   ```
   Zero `E3001`/`E3006` exemptions; `W1031` is a hard failure.
3. **Run the 14-rule WAF Policy-as-Code + SARIF gate and repo-wide Cedar prover:**
   ```bash
   python tools/policy_gate.py --lab <slug> --strict
   python tools/prove_all_cedar.py
   ```
4. **Check mandatory template conventions:**
   Read [references/template-invariants.md](references/template-invariants.md) before adding S3 buckets, DynamoDB tables, Lambdas, or lowercase-only S3 Vectors/Tables bucket names.
