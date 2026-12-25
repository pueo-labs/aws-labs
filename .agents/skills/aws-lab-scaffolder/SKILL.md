---
name: aws-lab-scaffolder
description: >-
  Scaffolds, wires, and validates a complete industry-grounded AWS Data and AI
  prototype lab with CloudFormation IaC, dual-mode boto3 handler, synthetic
  fixtures, plan/deploy/validate/destroy scripts, Stubber wire tests, and
  Studio/catalog registration. Use when asked to create a new lab under labs/
  or prototype a new AWS service in aws-labs. Do not use for modifying an
  existing template only (use aws-cfn-schema-architect).
---

# AWS Lab Scaffolder

Build a new self-contained, production-pilot-grade lab under `labs/<slug>/` that passes all CI gates on the first push.

## Step-by-Step Build Workflow ($0.00 AWS Spend)

1. **Research exact schemas & SDK wire shapes first:**
   ```bash
   python tools/aws_research.py cfn-schema <AWS::Service::Resource> --full
   python tools/aws_docs.py api-ref <service> <Operation>
   python tools/aws_docs.py regional-matrix <AWS::Service::Resource>
   ```
2. **Generate a portable starter skeleton (zero hardcoded paths):**
   ```bash
   python tools/aws_research.py scaffold <slug> --title "<Title>" --industry "<Industry>"
   ```
3. **Implement dual-mode code & lifecycle scripts:**
   - Reuse `shared/aws_labs_core/lab_cli.py` (`run_plan_cli`, `run_deploy_cli`, `run_validate_cli`, `run_destroy_cli`) and `shared/aws_labs_core/aws_client.py` (`default_boto_config()`).
   - Include sibling Lambda zip fixture-path fallback (`parent.parent / "fixtures"` and `parent / "fixtures"`).
   - Honor both `mode="offline"` and `force_offline=True`; set `EXECUTION_MODE: aws` in `infra/template.yaml`.
   - Write at least one **positive control**, one **deliberate negative control**, and a real `botocore.stub.Stubber` wire-contract test in `tests/test_lab.py`.
4. **Register the new lab across the repository:**
   Read [references/registration-checklist.md](references/registration-checklist.md) for the exact files to update (`pricing/us-west-2.json`, `catalog/index.html`, `catalog/workbench.js`, `README.md`, `ROADMAP.md`, and `generate-matrix`).
5. **Run all verification gates before committing:**
   ```bash
   python tools/aws_research.py generate-matrix --out docs/LAB_MATRIX.md
   make test && make audit && make validate-all
   ```
