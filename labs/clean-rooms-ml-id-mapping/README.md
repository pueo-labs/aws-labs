# AWS Clean Rooms ML & Incremental ID Mapping (Entity Resolution)

**Industry:** Retail Media Lookalike Modeling & Privacy-Preserving Attribution (*Harbor & Loom Synthetic Media*)  
**Status:** Offline validated (`cfn-lint 1.64.0`, `botocore 1.45.8` `Stubber`, 14-rule WAF Policy-as-Code) · **$0.00 AWS spend**

## Architecture

Pairs `AWS::EntityResolution::IdNamespace` + `IdMappingWorkflow` with `AWS::CleanRooms::IdNamespaceAssociation`, `IdMappingTable`, approved SQL `AnalysisTemplate` (`HAVING COUNT >= 25`), and `AWS::CleanRoomsML::TrainingDataset` for privacy-preserving lookalike modeling with zero raw partner PII exchange.

## Quick Commands (`$0.00` Offline)

```bash
python labs/clean-rooms-ml-id-mapping/scripts/plan.py --run-id CrMl01
python labs/clean-rooms-ml-id-mapping/scripts/validate.py --run-id CrMl01 --offline
```
