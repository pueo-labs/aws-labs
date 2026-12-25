# AgentCore Managed Browser + Continuous Online Evaluation

**Industry:** E-Commerce & Travel Supplier Compliance Verification (*Halcyon Synthetic Travel Ops*)  
**Status:** Offline validated (`cfn-lint 1.64.0`, `botocore 1.45.8` `Stubber`, 14-rule WAF Policy-as-Code) · **$0.00 AWS spend**

## Architecture

Provisions an `AWS::BedrockAgentCore::BrowserCustom` with Web Bot Auth (`BrowserSigning: Enabled: true`) and TLS-encrypted S3 session recording (`RecordingConfig`), paired with a deterministic `CodeBased` `AWS::BedrockAgentCore::Evaluator` wired via `Fn::GetAtt EvaluatorId` into `AWS::BedrockAgentCore::OnlineEvaluationConfig` for continuous CloudWatch trace grading.

## Quick Commands (`$0.00` Offline)

```bash
python labs/agentcore-browser-online-eval/scripts/plan.py --run-id BrEval01
python labs/agentcore-browser-online-eval/scripts/validate.py --run-id BrEval01 --offline
```
