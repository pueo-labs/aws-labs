# Amazon S3 Tables & Athena: Managed Iceberg Cold-Chain Telemetry Lakehouse

**Status: offline validated (`2026-12-24`, zero AWS spend).**

**Industry scenario:** Meridian Synthetic Cold-Chain Logistics (Global Logistics & Supply Chain). Tracks synthetic biologics reefer container temperature excursions across global corridors.

## Architecture

```mermaid
flowchart LR
  IOT["Synthetic Cold-Chain Telemetry"] --> TBL["Amazon S3 Tables (TableBucket + Iceberg Table + Auto Compaction)"]
  TBL -->|Partition Pruning| ATH["Amazon Athena WorkGroup (BytesScannedCutoffPerQuery = 100 MB)"]
  ATH -->|Allowed Pruned Query| RES["S3 Results Bucket (1-day lifecycle expiry)"]
  ATH -->|"Full Unpruned Scan > 100 MB"| CUT["Hard Cancelled by WorkGroup Cutoff"]
```

## Positive & Negative Controls

- **Positive control:** Partition-pruned query (`shipment_date = '2026-12-20'` AND `corridor_id = 'NRT-SEA'`) scans 1 of 4 partitions (14 MB, well under the 100 MB cutoff) and returns the NRT-SEA excursion containers.
- **Negative control:** Full unpruned table scan attempts 159 MB (> 100 MB `BytesScannedCutoffPerQuery`) and is hard-cancelled by the Athena WorkGroup before incurring runaway scan spend.

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-24** before any free tier or credits.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.005 | Athena $5/TB scanned (10 MB minimum = ~$0.00005/query) + S3 Tables compaction/requests (~$0.004) |
| Idle day | ~0.00 | Zero idle query compute; tiny Iceberg metadata storage |
| Persistent charges if not destroyed | ~0.0005/day | Minimal S3 Tables storage until destroyed; Athena results auto-expire in 1 day |
