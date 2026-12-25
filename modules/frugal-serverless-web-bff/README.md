# Module: `frugal-serverless-web-bff`

Reusable Cognito `LITE` tier + API Gateway HTTP API (JWT-authenticated, throttled) + serverless BFF Lambda pattern extracted from `labs/agentcore-member-services`.

## Key Controls
- `UserPoolTier: LITE` ($0.0055/MAU list price before any free tier) with `AllowAdminCreateUserOnly: true` (no public sign-up).
- Throttled `$default` stage (`2 rps` / `5 burst` default).
- 1-day CloudWatch LogGroup retention.

## What Changes Before Production
- Add AWS WAF, custom TLS domain + ACM certificate, MFA/passkey enforcement on Cognito, and structured access logs.
