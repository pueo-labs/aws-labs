# AgentCore Enterprise Gateway: Rate Limits, Workload Identity & Cedar

**Industry:** Telecom & Multi-Tenant B2B AI Platform Engineering (*Solari Synthetic Telecom*)  
**Status:** Offline validated (`cfn-lint 1.64.0`, `cedarpy` proof, `botocore 1.45.8` `Stubber`, 14-rule WAF Policy-as-Code) · **$0.00 AWS spend**

## Architecture

Combines `AWS::BedrockAgentCore::Runtime`, versioned `AWS::BedrockAgentCore::RuntimeEndpoint`, `AWS::BedrockAgentCore::WorkloadIdentity`, `AWS::BedrockAgentCore::GatewayRateLimit` (per-tool and per-principal RPM/TPM guard against runaway loops), and Cedar `ENFORCE` `PolicyEngine`/`Policy` restricting SLA credits to `enterprise` tenants within `$1..$250`.

## Quick Commands (`$0.00` Offline)

```bash
python labs/agentcore-gateway-traffic-governance/scripts/plan.py --run-id GwGov01
python labs/agentcore-gateway-traffic-governance/scripts/validate.py --run-id GwGov01 --offline
```
