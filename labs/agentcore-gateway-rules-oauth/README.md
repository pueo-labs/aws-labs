# AgentCore Gateway Rules, Configuration Bundles & OAuth2 Credential Provider

**Industry:** B2B Wealth Advisory & Regulated Partner Integrations (*Veridian Synthetic Wealth*)  
**Status:** Offline validated (`cfn-lint 1.64.0`, `botocore 1.45.8` `Stubber`, 14-rule WAF Policy-as-Code) · **$0.00 AWS spend**

## Architecture

Demonstrates priority-ordered `AWS::BedrockAgentCore::GatewayRule` path routing (`/wealth/*`) with circuit-breaker failover, versioned `AWS::BedrockAgentCore::ConfigurationBundle` compliance thresholds, and `AWS::BedrockAgentCore::OAuth2CredentialProvider` so agents invoke partner tools without static API secrets.

## Quick Commands (`$0.00` Offline)

```bash
python labs/agentcore-gateway-rules-oauth/scripts/plan.py --run-id GwRule01
python labs/agentcore-gateway-rules-oauth/scripts/validate.py --run-id GwRule01 --offline
```
