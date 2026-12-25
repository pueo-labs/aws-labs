# Reusable Modules & Shared Lifecycle Engine

Per [README.md](../README.md) and [ROADMAP.md](../ROADMAP.md), reusable IaC modules are extracted only after a lab proves the boundary cleanly.

## Currently Extracted Reusable Components

- **`shared/aws_labs_core/lifecycle.py`**: Shared sandbox lifecycle contract used across all labs:
  - Strict `RunId`, 12-digit `--allowed-account-id`, and IAM caller principal normalization
  - Early inventory persistence right after `create-stack` returns (so failed/interrupted deploys always have a cleanup record)
  - Fallback teardown discovering CloudFormation stacks by deterministic name even when local inventory is absent
  - Pure 3-valued `classify_teardown(observations, expected_keys)` where `unknown` or missing expected checks are never `clean`
  - Single-source `excluded_from_frugal_defaults(manifest["frugal_defaults"])` preventing price-card/manifest drift
  - Strict venv `run_cfn_lint` helper with `--parameters`, zero `E3001`/`E3006` exemptions, and `W1031` enforcement
- **`shared/aws_labs_core/render_claims.py`**: Digest-bound claim freshness evaluator comparing committed redacted receipts against current `infra/template.yaml` SHA-256 bytes.
- **`shared/aws_labs_core/lab_cli.py`**: Standard `plan`, `deploy`, `validate`, and `destroy` CLI wrappers ensuring consistent flags and exit codes across every lab.

## Extraction Criteria for Shared CloudFormation Modules

A CloudFormation fragment earns extraction into `modules/<name>/` only after:
1. At least two labs share the exact IAM/service boundary without fixture coupling;
2. Inputs, outputs, permission assumptions, and production-hardening deltas are explicitly documented;
3. Strict `cfn-lint --parameters` and negative mutant tests pass offline.
