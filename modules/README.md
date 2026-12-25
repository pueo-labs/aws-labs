# Reusable CloudFormation Modules & Shared Lifecycle Engine

Per [README.md](../README.md) and [ROADMAP.md](../ROADMAP.md), reusable IaC modules are extracted once labs prove a clean, fixture-free boundary.

## Extracted CloudFormation Modules (`cfn-lint` Verified)

| Module | Resources | Extracted From | Docs |
| --- | --- | --- | --- |
| `modules/agentcore-policy-gateway/` | `PolicyEngine`, `GatewayRole` (scoped IAM + policy eval), `Gateway` (`ENFORCE`), `ResourcePolicy` | `agentcore-member-services`, `agentcore` | [README](agentcore-policy-gateway/README.md) |
| `modules/frugal-serverless-web-bff/` | `Cognito::UserPool` (`LITE`, admin-create-only), throttled `ApiGatewayV2::Api` + `JWT` Authorizer, 1-day `LogGroup`, BFF `Lambda` | `agentcore-member-services` | [README](frugal-serverless-web-bff/README.md) |
| `modules/frugal-s3-athena-workgroup/` | Encrypted TLS-only `S3::Bucket` (1-day expiry) + `Athena::WorkGroup` (`BytesScannedCutoffPerQuery`) | `s3-tables-lakehouse` | [README](frugal-s3-athena-workgroup/README.md) |

## Shared Lifecycle Engine (`shared/aws_labs_core/`)

- **`shared/aws_labs_core/lifecycle.py`**: Sandbox account allowlist, IAM principal normalization, deterministic Lambda zip bundling (`package_lambda_zip` + SHA-256 digests), early inventory writes before CloudFormation waits, fallback destroy (including `ROLLBACK_COMPLETE`/`ROLLBACK_FAILED`), pure 3-valued `classify_teardown` (`unknown != clean`), and strict venv `run_cfn_lint`.
- **`shared/aws_labs_core/render_claims.py`**: Digest-bound receipt freshness checker that automatically flips claims to `stale` when `infra/template.yaml` bytes change.
- **`shared/aws_labs_core/lab_cli.py`**: Unified `plan`, `deploy`, `validate` (strict `--offline` vs live), and `destroy` CLI wrappers.
