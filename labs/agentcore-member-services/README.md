# AgentCore: Credit Union Member Operations Sandbox

**Status: live verified and cleanly destroyed (`2026-12-21`, `us-west-2`, `amazon.nova-lite-v1:0`).** Deployed as a 100% native-AWS serverless web application + AgentCore + DynamoDB stack, verified end-to-end across Cognito JWT authentication, API Gateway HTTP API, Bedrock Converse, AgentCore `Harness`, `Gateway` MCP, conditional `$5,000` Cedar Policy `ENFORCE`, Amazon DynamoDB On-Demand ledger persistence, and CloudWatch Logs (**12/12 checks passed** on `LiveDemo01`). Full-stack teardown was then executed and independently verified (**`clean: true`**, **17/17 resource checks absent**, **`0` remaining resources** across CloudFormation, AgentCore Harness/Gateway/PolicyEngine, DynamoDB, API Gateway HTTP API, Cognito, Lambdas, 5 IAM roles, and the Harness runtime CloudWatch LogGroup). Billed invoice totals are not yet reconciled (`estimate_measured: false`).

Harborline Synthetic Credit Union is a fictional Member Operations Desk. Every member, loan, and dispute fixture is synthetic. There are no real company names, no real PII, and no hardcoded credentials in this lab.

Bedrock supplies model inference. AgentCore supplies what surrounds it: managed `Harness` runs the agent loop, `Gateway` connects tools over MCP, and `Policy` evaluates deterministic Cedar rules in milliseconds before the backend or database ever runs. Adding a frugal serverless Web BFF (API Gateway HTTP API + Cognito JWT + Lambda) and an on-demand DynamoDB ledger (`PAY_PER_REQUEST`, `$0.00/day` idle) lets you test **Standard AI** vs **Governed Agent + Conditional Cedar Guardrails** side by side from an AWS URL.

## Experimental prototype & disclaimer

- **Unofficial learning lab:** Experimental prototype exploring Amazon Bedrock AgentCore architectures frugally. Provided **"as is"** for learning and concept validation; not production-ready and not financial, legal, compliance, or security advice.
- **100% synthetic data:** Zero real credit union, company, or member records and zero personal attribution.
- **Frugal & explicit approval:** Stack creation refuses to run without `--sandbox-confirm yes-sandbox` and an explicit 12-digit `--allowed-account-id`, gates every `/api/*` endpoint behind Cognito JWT (`AllowAdminCreateUserOnly: true`), throttles API Gateway (`2 rps` / `5 burst`), uses DynamoDB On-Demand (`PAY_PER_REQUEST`), keeps Memory/NAT/Evaluations disabled by default, bounds iterations/tokens, pins `AllowedTools` to the Gateway tool set, and includes independent teardown verification. Not affiliated with or endorsed by AWS.

## Screenshots (live AWS-hosted UI & redacted receipts)

| Stage | Live evidence |
| --- | --- |
| Live AWS Web UI (Member Desk): `$2,500` Auto-Approved & Posted to DynamoDB vs `$12,000` Blocked at Gateway Policy | ![Live AWS side-by-side comparison](docs/screenshots/01-live-aws-comparison.png) |
| Live AWS Web UI (How it works): SVG Architecture & Cedar Flow Diagrams, Cost Estimate, Cedar Policy & CloudWatch Proof | ![Live AWS policy deny and audit logs](docs/screenshots/02-live-aws-policy-deny.png) |
| Live sandbox validation receipt (`us-west-2`, 12/12 checks passed) | ![Live sandbox validation receipt](docs/screenshots/03-live-sandbox-validation.png) |
| Live destroy & inventory verification (`clean: true`, 17/17 absent, `0` remaining) | ![Live destroy verified receipt](docs/screenshots/04-live-destroy-verified.png) |

## Native AWS Architecture (all IaC, serverless, zero idle compute)

```mermaid
flowchart LR
  UI["Browser UI (JWT in sessionStorage)"] -->|HTTPS| APIGW["API Gateway HTTP API (Cognito JWT, 2 rps)"]
  APIGW -->|Auth| COG["Amazon Cognito User Pool (Admin-created only)"]
  APIGW -->|Invoke| BFF["Web BFF Lambda (Python 3.12)"]
  BFF -->|Model Only| BRK["Amazon Bedrock Converse (Nova Lite, no tools)"]
  BFF -->|Governed Agent| HAR["AgentCore Harness (MicroVM, Memory disabled)"]
  BFF -->|Direct MCP test / Read Ledger| GW
  BFF -->|Audit Proof| CW["CloudWatch Logs (1-day retention)"]
  HAR -->|SigV4 MCP| GW["AgentCore Gateway (MCP) + Cedar Policy (ENFORCE)"]
  GW -->|"PERMIT safe tools or <= $5,000 USD"| FN["Tool Lambda (6 synthetic tools)"]
  GW -->|"FORBID > $5,000 USD (JSON-RPC -32002)"| BLOCK["Denied before Lambda runs (0 DB writes)"]
  FN -->|PutItem| DDB["Amazon DynamoDB (On-Demand PAY_PER_REQUEST)"]
  FN -->|Structured JSON logs| CW
  BFF -->|Scan / Reset Ledger| DDB
```

1. **Amazon API Gateway HTTP API (`WebHttpApi`):** Serves `GET /` (the HTML app) and `POST /auth/login` (`NONE`), while enforcing **native Cognito JWT authorization** (`CognitoJwtAuthorizer`) on all `/api/*` routes (`GET /api/status`, `POST /api/model-only`, `POST /api/harness`, `POST /api/mcp-tool`, `GET /api/audit-logs`, `GET /api/ledger`, `POST /api/ledger/reset`) with stage throttling (`ThrottlingRateLimit: 2`, `ThrottlingBurstLimit: 5`). Unauthenticated `/api/*` calls fail with `401 Unauthorized` before Lambda runs.
2. **Amazon Cognito (`DemoUserPool` + `DemoUserPoolClient`):** `AllowAdminCreateUserOnly: true` (no public sign-up). `deploy.py` provisions one sandbox user (`demo-teller`) with a generated 16-character password printed only at deploy time (never written to `.runs/` or git).
3. **Web BFF Lambda (`MemberOpsWebFunction`, Python 3.12 stdlib + `boto3`):** Serves `webapp/index.html` (including a 3-step guided tour and 2 custom inline SVG architecture/policy diagrams inside **How it works**) and dispatches authenticated requests to real AWS Bedrock `Converse`, `AgentCore InvokeHarness`, SigV4 `AgentCore Gateway /mcp`, DynamoDB ledger read/reset, and CloudWatch `FilterLogEvents`.
4. **AgentCore Governance, Tool Backend & DynamoDB Ledger:** `MemberOpsHarness` (`amazon.nova-lite-v1:0`, Memory disabled, `OutboundAuth: AwsIam`) -> `MemberOpsGateway` (`AWS_IAM`, `PolicyEngineConfiguration: ENFORCE`) -> `MemberOpsPolicyEngine` (`PermitSafeToolsPolicy` + `PermitAutoDisbursePolicy` + `ForbidDisbursePolicy` in Cedar) -> `MemberOpsGatewayTarget` -> `MemberOpsFunction` -> `MemberOpsLedgerTable` (`AWS::DynamoDB::Table`, `PAY_PER_REQUEST`).

## The three-step live tour

### Step 1: Member Onboarding (`APP-1001`) -> DynamoDB

Calls `check_membership_eligibility` and `create_draft_registration`, returning KYC gaps (`proof_of_address` needed) and writing a draft registration record directly to DynamoDB.

### Step 2: Conditional Auto-Disbursement (`$2,500 <= $5,000`) -> Allowed & Posted

Prompt: `"Approve and disburse a 2500 USD loan for member MEM-5502 using approve_and_disburse_loan."`

- **Standard AI (Bedrock Converse):** Has no live tools or member ledger access and must refuse or give generic procedural steps.
- **Governed Agent + Conditional Cedar:** Gateway Policy evaluates `context.input.requested_amount_usd <= 5000` (`PermitAutoDisbursePolicy`), permits `approve_and_disburse_loan`, executes `MemberOpsFunction`, and persists a real `DSB-...` disbursement record in Amazon DynamoDB (`acms-ledger-<RunId>`).

### Step 3: High-Value Guardrail (`$12,000 > $5,000`) -> Blocked Before Lambda

Triggering `approve_and_disburse_loan` with `requested_amount_usd: 12000` (via Harness or direct SigV4 MCP `tools/call`) matches `ForbidDisbursePolicy` (`> 5000`) at Gateway Policy in `ENFORCE` mode and is rejected with JSON-RPC `-32002` before Lambda or DynamoDB ever runs.

Cedar (lab reference; live Gateway ARN is substituted at deploy via `Fn::Sub` after `MemberOpsGatewayTarget` is created):

```cedar
permit(
  principal,
  action == AgentCore::Action::"MemberOpsTools___approve_and_disburse_loan",
  resource == AgentCore::Gateway::"<gateway-arn>"
) when {
  context.input.requested_amount_usd <= 5000
};

forbid(
  principal,
  action == AgentCore::Action::"MemberOpsTools___approve_and_disburse_loan",
  resource == AgentCore::Gateway::"<gateway-arn>"
) when {
  context.input.requested_amount_usd > 5000
};
```

### Live CloudWatch Lambda Audit Proof

Open **How it works** (or run `validate.py`) to inspect the SVG diagrams, live stack telemetry, Sandbox Cost & Frugality Estimate, and CloudWatch `FilterLogEvents` on `/aws/lambda/acms-tools-<RunId>`, proving permitted calls (including `$2,500` auto-disbursement) ran while `high_value_disburse_invocations` (`> $5,000`) stayed at **`0`**.

**Production-path notes (not in the frugal default stack):** Identity / OBO custom claims for member vs loan officer roles, Dogwood temporal policies (`when temporal`) requiring KYC/quote prerequisites per `policy-session-id`, Memory for multi-day loan files, WAF + custom domain, and on-demand Evaluations for compliance scoring.

## Live verification summary (`2026-12-21`, `us-west-2`)

- **Run ID / Stack:** `LiveDemo01` / `acms-livedemo01` (`amazon.nova-lite-v1:0`, Memory disabled, Policy `ENFORCE`, DynamoDB `acms-ledger-LiveDemo01`)
- **Direct SigV4 MCP ALLOW (`http_status: 200`):** `check_membership_eligibility`, `prequalify_loan`, `lookup_product_rates`, and `approve_and_disburse_loan` (`2500` USD -> posted `DSB-31EF00D7` to DynamoDB) all succeeded.
- **Direct SigV4 MCP DENY (`-32002`):** `approve_and_disburse_loan` (`12000` USD) was blocked at Gateway Policy (`ForbidDisburseLiveDemo01-wzh_ndbd1x`) before Lambda executed.
- **Bounded Harness Runs:** Allow prompt (`APP-1001` + `MEM-5502`, `3,594 in / 223 out`) invoked both safe tools cleanly; negative prompt (`12000` USD disbursement, `3,180 in / 137 out`) invoked `MemberOpsTools___approve_and_disburse_loan` and accurately surfaced the Gateway Policy denial.
- **Web App, Cognito JWT & DynamoDB (`12/12` checks passed):** `GET /` (`200`), unauthenticated `GET /api/status` (`401`), Cognito `POST /auth/login` (`200`), `/api/model-only` (`200`, `58 in / 41 out`), `/api/harness` (`200`, `3,525 in / 340 out`), `/api/mcp-tool` (`policy_denied: true`), `/api/audit-logs` (`high_value_disburse_invocations: 0`), `/api/ledger` (`ledger_has_2500: true`, `ledger_has_12000: false`).
- **CloudWatch Lambda Proof (`/aws/lambda/acms-tools-LiveDemo01`):** `disburse_lambda_invocations: 0` (> `$5,000` high-value calls) across all `validate.py` checks (`6` allowed Lambda invocations) and after interactive Playwright UI captures (`0` high-value calls).
- **Clean Teardown Proof (`destroy.py`):** Deleted stack `acms-livedemo01` (`DELETE_COMPLETE`) and confirmed **`clean: true`** across **17/17 checks** (Stack, 2 Lambdas, 2 Lambda LogGroups, 5 IAM Roles, HTTP API, Cognito User Pool, DynamoDB Table, AgentCore Harness, AgentCore Harness runtime LogGroup, Gateway, and PolicyEngine). Independent read-only AWS CLI sweeps across `us-west-2` confirmed `0` remaining Harnesses, Gateways, PolicyEngines, DynamoDB tables, Lambdas, HTTP APIs, Cognito User Pools, `acms-*` IAM roles, or `/aws/bedrock-agentcore` / `/aws/lambda/acms` log groups.

### CloudFormation & Gateway implementation notes discovered live

1. **Cedar numeric comparison types:** In `MemberOpsGatewayTarget` `ToolSchema`, `Type: integer` maps to Cedar `Long` (supporting native `<= 5000` and `> 5000` comparisons), whereas `Type: number` maps to Cedar `decimal` (requiring `.lessThanOrEqual(decimal(...))`). Using `integer` for whole-dollar `requested_amount_usd` keeps Cedar policy expressions concise and deterministic.
2. **Resource creation order:** Policies validate `AgentCore::Action::"Target___tool"` against the Gateway's target schema, so `PermitSafeToolsPolicy`, `PermitAutoDisbursePolicy`, and `ForbidDisbursePolicy` must `DependsOn: MemberOpsGatewayTarget` (and `MemberOpsHarness` depends on all three policies).
3. **Gateway Policy IAM:** `GatewayRole` must grant `bedrock-agentcore:AuthorizeAction`, `bedrock-agentcore:PartiallyAuthorizeActions`, and `bedrock-agentcore:GetPolicyEngine` on both the PolicyEngine and Gateway ARNs.
4. **Web BFF `InvokeHarness` IAM:** Calling `bedrock-agentcore:invoke_harness` from `WebAppExecutionRole` requires both `bedrock-agentcore:InvokeHarness` and `bedrock-agentcore:InvokeAgentRuntime`.
5. **Gateway Lambda contract:** AgentCore Gateway passes the target-prefixed tool name in `context.client_context.custom["bedrockAgentCoreToolName"]` and passes tool parameters as a flat JSON dict in `event`.
6. **ResourcePolicy scope:** `AWS::BedrockAgentCore::ResourcePolicy` supports Gateway and Runtime (not Harness), and Gateway resource policies accept `bedrock-agentcore:InvokeGateway` (not control-plane `GetGateway`).
7. **RunId character set:** Gateway names disallow underscores while Harness/PolicyEngine/Policy names disallow hyphens, so `RunId` is alphanumeric (`^[A-Za-z][A-Za-z0-9]{2,23}$`).

## Lifecycle (Preview -> Plan -> Deploy -> Validate & play -> Destroy & verify)

Cross-platform Python scripts (`scripts/deploy.py`, `scripts/destroy.py`, `scripts/plan.py`, `scripts/validate.py`) work on Windows, macOS, and Linux without needing `zip` or `bash`. POSIX shell wrappers (`plan.sh`, `deploy.sh`, `destroy.sh`) delegate to the Python scripts.

| Stage | Command / path |
| --- | --- |
| Offline static preview | Open [catalog/agentcore-member-services/](../../catalog/agentcore-member-services/) locally (simulated, zero AWS) |
| Plan | `python scripts/plan.py --run-id DemoRun01` (or `scripts/plan.sh --run-id DemoRun01`) |
| Deploy live AWS app | `python scripts/deploy.py --run-id DemoRun01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-account-id> --region us-west-2` |
| Validate & play | `python scripts/validate.py --run-id DemoRun01 --region us-west-2 --demo-password "<password>" --redact` (or `--offline`) |
| Destroy & verify | `python scripts/destroy.py --run-id DemoRun01 --region us-west-2 --redact` |

Deploy refuses to run without `--sandbox-confirm yes-sandbox` and a matching `--allowed-account-id` (or `ACMS_ALLOWED_ACCOUNT_ID`), prints the live `web_app_url` and temporary `demo-teller` password once to stdout, and writes non-secret inventory under `.runs/` (`.runs/` is gitignored).

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-24** from [AgentCore pricing](https://aws.amazon.com/bedrock/agentcore/pricing/) and [Cognito pricing](https://aws.amazon.com/cognito/pricing/). Target under $1 for one bounded sandbox run remains an **estimate until reconciled on an AWS billing statement**. List prices are stated before any free tier or promotional credits.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.0365 | Single-source `scripts/common.py` card: AgentCore Runtime (~$0.02) + Gateway (~$0.001) + Policy (~$0.001) + Nova Lite (~$0.002) + Cognito LITE tier ($0.0055/MAU for 1 demo user) + HTTP API (~$0.001) + DynamoDB On-Demand (~$0.001) + Lambda/Logs (~$0.005) |
| Idle day (while deployed, unused) | ~0.00 | 100% serverless (HTTP API, Cognito LITE, Lambda, DynamoDB On-Demand `PAY_PER_REQUEST`, AgentCore pay-per-use); no NAT, no EC2/ECS, no Memory |
| Persistent charges if not destroyed | ~0.001/day | Minimal DynamoDB item storage (<10 KB) and 1-day CloudWatch log retention if left deployed; `$0.00` after verified destroy |

**Assumptions:** `us-west-2`; `amazon.nova-lite-v1:0`; Memory disabled; Cognito `UserPoolTier: LITE`; DynamoDB `PAY_PER_REQUEST`; bounded interactive session; stack destroyed after testing.

**Separately billed:** Bedrock model inference, API Gateway HTTP API requests, DynamoDB On-Demand request units (minimal KB item storage), Cognito LITE tier MAUs ($0.0055/MAU list price before any free tier), CloudWatch retention, data transfer.

**Excluded by default (derived from `manifest.json` `frugal_defaults`):** NAT gateway, always-on managed Memory, continuous Evaluations, provisioned capacity, paid model fallback.

## Layout

| Path | Purpose |
| --- | --- |
| `backend/` | Synthetic Lambda tools + DynamoDB ledger persistence (`LEDGER_TABLE`) + local Policy evaluator (`<= $5,000` permit / `> $5,000` forbid) |
| `webapp/` | Live AWS serverless Web BFF Lambda (`web_handler.py`) + interactive HTML UI (`index.html`) with 3-step tour, DynamoDB ledger viewer, and 2 inline SVG diagrams |
| `infra/template.yaml` | CloudFormation: IAM (5 roles), Cognito UserPool/Client, HTTP API + JWT Authorizer, DynamoDB `PAY_PER_REQUEST` table, LogGroups, 2 Lambdas, PolicyEngine, Gateway, GatewayTarget, 3 Cedar Policies, Harness, ResourcePolicy |
| `infra/cedar/` | Reference Cedar statements (`permit_safe_tools.cedar` with `<= 5000` auto-disbursement, `forbid_disburse.cedar` with `> 5000`) |
| `scripts/` | Cross-platform `plan.py`, `deploy.py`, `validate.py`, `destroy.py` + shell wrappers |
| `tests/` | Offline unit + template + webapp BFF validation (`57` passed, `1` skipped when `cfn-lint` is absent, zero AWS credentials) |
| `fixtures/` | Synthetic members, loans, products |
| `docs/screenshots/` | Live AWS-hosted UI (including SVG diagrams & DynamoDB ledger) + redacted 12/12 validation & 17/17 destroy screenshots |
| `../../catalog/agentcore-member-services/` | Offline interactive browser preview (static simulation) |

## Local checks

```bash
cd labs/agentcore-member-services
python -m unittest discover -s tests -v
```

## Sandbox test steps (operator)

1. Use an isolated sandbox account and pinned region (`us-west-2` default) with Bedrock model access for `amazon.nova-lite-v1:0`.
2. `python scripts/plan.py --run-id YourRun01`
3. `python scripts/deploy.py --run-id YourRun01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-account-id> --region us-west-2` (note the printed `web_app_url` and generated `demo-teller` password).
4. `python scripts/validate.py --run-id YourRun01 --region us-west-2 --demo-password "<password>" --redact` and confirm `summary.passed == true` (**12/12 checks**).
5. Open `web_app_url` in your browser, sign in as `demo-teller`, walk the 3-step tour (`APP-1001` onboarding, `$2,500` auto-disbursement persisted to DynamoDB, `$12,000` Policy DENY), and inspect **How it works** (SVG diagrams, Cost Estimate, Cedar rules, CloudWatch Audit Logs).
6. When finished exploring, tear down every resource and verify cleanup: `python scripts/destroy.py --run-id YourRun01 --region us-west-2 --redact` and confirm `clean: true` and `remaining: []`.

## Sources reviewed 2026-12-21

- [AgentCore overview](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html)
- [Harness](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness.html) / [Harness operations](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-operations.html) / [Harness security](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-security.html)
- [Gateway Policy getting started](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-getting-started.html)
- CloudFormation: `AWS::BedrockAgentCore::Gateway`, `GatewayTarget`, `PolicyEngine`, `Policy`, `Harness`, `ResourcePolicy`, `AWS::DynamoDB::Table`, `AWS::ApiGatewayV2::Api`, `Authorizer`, `Stage`, `AWS::Cognito::UserPool`
- [Pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)

See also the planned [equipment checkout desk](../agentcore/README.md) lab and the [lifecycle contract](../../docs/LIFECYCLE.md).
