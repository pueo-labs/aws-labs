# Lab lifecycle and frugality contract

| Stage | Required evidence |
| --- | --- |
| Preview | Works locally without AWS credentials, external requests or spend; labels synthetic events clearly. |
| Plan | Names account class, region, template version and digest, permissions, short-lived resources, optional services, and what else could incur a charge. |
| Deploy | Explicitly authorized, allowlisted sandbox account and region only. Unique run ID, no public endpoint, no broad agent permissions, no recurring paid CI, no paid fallback. Persist only a local run inventory without secrets. |
| Validate & play | Bounded requests, steps, tokens and session lifetime; a small interactive exercise and deterministic assertions check actual effects, including one deliberate negative control. Record observed usage and failure categories without raw prompts or secrets. |
| Destroy & verify | Stop lab sessions, delete only run-owned resources, wait for terminal stack state, and independently inventory resources against the run manifest. A failed or unknown check is not clean. Retry scoped cleanup safely; preserve unowned/shared resources and report any retained or delayed resources. |

The price card should show a **single run**, an **idle day**, and **persistent charges**, with unit prices, assumptions, date, and separately billed services. Report estimates, observed usage, and reconciled billing as distinct. No free-tier or credit assumptions. A target such as **under $1 before credits** is an estimate until live evidence supports it. Budget alerts, rate limits and session limits are not an account-wide dollar cap; the supported guaranteed no-AWS-spend path is offline.

Test interrupted deploy, already-deleted cleanup, retained resources, and unchanged shared settings. Logs, objects, model/eval artifacts, sessions, secrets, and API-created resources need explicit ownership and cleanup checks. Avoid NAT, hosted UI, durable storage, continuous evaluations, provisioned capacity, commitments, subscriptions and broad telemetry toggles by default.

Use [CloudFormation quick-create links](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cfn-console-create-stacks-quick-create-links.html) only after a versioned S3 template artifact and trusted publication path exist. The button opens AWS review; it never stores credentials or executes an apply. Local template download and a CLI path should not require a hosted service. See [AWS Budget actions](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-controls.html) and [the AWS Agentic AI Lens](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentic-ai-lens.html).
