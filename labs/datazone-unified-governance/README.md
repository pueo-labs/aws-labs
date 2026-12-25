# Amazon DataZone V2 / SageMaker Unified Studio: Data Mesh Policy Governance

**Industry:** Enterprise Data Mesh & AI Governance (*Aegis Synthetic Data Mesh*)  
**Status:** Offline validated (`cfn-lint 1.64.0`, `botocore 1.45.8` `Stubber`, 14-rule WAF Policy-as-Code) · **$0.00 AWS spend**

## Architecture

Provisions an Amazon DataZone V2 / SageMaker Unified Studio `Domain`, `DomainUnit`, consumer AI `Project`, and scoped `PolicyGrant` governing access to curated Glue/S3 data products so unapproved shadow agents and raw PII tables are blocked before downstream consumption.

## Quick Commands (`$0.00` Offline)

```bash
python labs/datazone-unified-governance/scripts/plan.py --run-id DzGov01
python labs/datazone-unified-governance/scripts/validate.py --run-id DzGov01 --offline
```
