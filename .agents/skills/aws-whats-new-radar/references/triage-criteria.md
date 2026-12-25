# AWS Launch Triage & Frugality Gate Criteria

## Qualifies as `deployable-lab`
- Introduces a distinct AWS Data or AI primitive (not a minor SDK field).
- Native CloudFormation resource schema exists in `cfn-lint` (`tools/aws_research.py cfn-schema`).
- Runs 100% pay-per-use / scale-to-zero (`$0.00/day` idle when stopped or destroyed).
- Core enforcement boundary can be proven with a **positive control + deliberate negative control** using 100% fictional synthetic fixtures.

## Classified as `docs-only-watching`
- Requires NAT Gateways (`~$32.85/mo`), OpenSearch Serverless 2-OCU floors (`~$350/mo`), provisioned RDS/Redshift/EKS clusters, or always-on Provisioned Throughput minimums.
- Lacks CloudFormation resource support and would require brittle custom-resource shims.
