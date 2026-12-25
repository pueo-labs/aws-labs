---
name: aws-teardown-verifier
description: >-
  Designs and verifies interrupted-deploy recovery, S3 bucket emptying before
  delete-stack, SIGINT trapping, AWS account ID redaction, repeat idempotent
  teardown, and read-only verify-clean proofs where unknown is never clean.
  Use when hardening deploy.py, destroy.py, verify_clean.py, or run.py, or
  writing offline stub-AWS teardown tests. Do not use for IAM or CFN syntax
  linting (use aws-cfn-schema-architect).
---

# AWS Teardown & Clean-Receipt Verifier

Eliminate orphan-resource paths and false-clean receipts using deterministic offline stub-AWS tests (`$0.00` spend).

## Non-Negotiable Teardown Invariants

1. **Early inventory before waiting:** `deploy_cfn_stack` writes minimal `.runs/<id>.inventory.json` immediately after `create-stack` / `update-stack` returns, before `wait stack-create-complete`.
2. **S3 bucket emptying & fallback destroy:** `destroy_cfn_stack` empties owned stack S3 buckets before `delete-stack`, falls back to CloudFormation stack discovery when local inventory is absent, and deletes `ROLLBACK_COMPLETE` / `ROLLBACK_FAILED` stacks cleanly across repeat runs without touching unowned resources.
3. **3-valued `classify_teardown` (`unknown != clean`):** Every resource check returns `absent`, `present`, or `unknown`. Any `AccessDeniedException`, timeout, or missing expected check sets `clean: false`.
4. **Unconditional teardown runner (`run.py` / `tools/lab_ctl.py run`):** Wraps deploy + validate in `try / finally`, traps `SIGINT` / `SIGTERM`, runs `destroy` + read-only `verify_clean`, and redacts all 12-digit AWS account IDs (ARN, JSON, colon, and free-text `"account <12-digits>"`).

## Reference & Verification Suite

- Read [references/known-bad-teardown-matrix.md](references/known-bad-teardown-matrix.md) for the exact 7 failure-mode fixtures every teardown suite must reject.
- Run offline qualification tests:
  ```bash
  pytest labs/agentcore/tests/test_qualification_offline.py labs/agentcore-member-services/tests/test_hardening_offline.py -v
  ```
