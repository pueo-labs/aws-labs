---
name: aws-teardown-verifier
description: >-
  Designs and tests interrupted-deploy recovery, idempotent teardown, and
  read-only verify-clean proofs where unknown or skipped checks are never clean.
  Use when hardening deploy.py, destroy.py, verify_clean.py, or run.py, or
  writing offline stub-AWS teardown tests.
---

# AWS Teardown Verifier

Use this skill to eliminate orphan-resource paths and false-clean receipts without spending AWS money.

## Non-Negotiable Teardown Invariants

1. **Write inventory before waiting:** `deploy.py` MUST persist a minimal inventory (`run_id`, `stack_name`, `stack_id`, `region`, `status: "CREATING"`) immediately after `create-stack` returns, before `wait stack-create-complete`.
2. **Destroy works without local inventory:** `destroy.py --run-id <id>` MUST fall back to `cloudformation describe-stacks --stack-name <deterministic_name>` when `.runs/<id>.inventory.json` is missing, and delete stacks in any non-deleted state including `ROLLBACK_COMPLETE` and `ROLLBACK_FAILED`.
3. **Unknown is NEVER clean:**
   - Every check produces one of three states: `absent`, `present`, or `unknown`.
   - `AccessDeniedException`, timeouts, or missing stack outputs produce `unknown` (never skipped, never `absent`).
   - `clean` is `True` if and only if `len(present) == 0`, `len(unknown) == 0`, and every expected resource check ran.
4. **Always-destroy orchestration:** `run.py` wraps deploy + validate in `try / finally` and traps `SIGINT` / `SIGTERM` so Ctrl-C still invokes destroy and writes a redacted receipt.

## Offline Verification Pattern

Test all failure modes with zero AWS spend using a fake `aws` executable on `PATH` (or monkeypatched runner):
- Failed `stack-create-complete` (`ROLLBACK_COMPLETE`) followed by `destroy.py`
- Missing `.runs/<id>.inventory.json` with an existing stack -> must call `delete-stack`
- Empty `outputs` in inventory -> `clean` MUST be `False`
- `AccessDeniedException` on log group delete or recheck -> `clean` MUST be `False`
- `ResourceStatus: DELETE_SKIPPED` in `list-stack-resources` -> `clean` MUST be `False`
- `SIGINT` after `create-stack` in `run.py` -> must still execute `delete-stack` and verify-clean
