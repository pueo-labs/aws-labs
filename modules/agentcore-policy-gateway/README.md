# Module: `agentcore-policy-gateway`

Reusable, fixture-free CloudFormation module extracted from `labs/agentcore-member-services` and `labs/agentcore`.

## What It Provisions
- `AWS::BedrockAgentCore::PolicyEngine`
- `AWS::IAM::Role` (`GatewayRole`) scoped to `lambda:InvokeFunction` on `ToolLambdaArn` plus `bedrock-agentcore:AuthorizeAction`, `PartiallyAuthorizeActions`, and `GetPolicyEngine`
- `AWS::BedrockAgentCore::Gateway` (`ProtocolType: MCP`, `AuthorizerType: AWS_IAM`, `PolicyEngineConfiguration.Mode: ENFORCE`)
- `AWS::BedrockAgentCore::ResourcePolicy` permitting only `AllowedInvokerPrincipalArn`

## What Changes Before Production
- Add customer-managed KMS keys, VPC endpoint policies, and multi-principal / Cognito JWT or OBO delegated identity authorization.
- Pair with formal Cedar policy specs verified via `cedarpy` / `cedar symcc` before deploying `AWS::BedrockAgentCore::Policy` statements.
