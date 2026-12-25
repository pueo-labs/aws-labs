# Amazon S3 Vectors: Sub-Penny Clinical Protocol Semantic Retrieval

**Status: offline validated (`2026-12-24`, zero AWS spend).**

**Industry scenario:** Pacific Synthetic Oncology Cooperative (Healthcare & Clinical Research). Fictional trial protocols only; zero real patient data.

## Why S3 Vectors?

Traditional vector databases often carry minimum always-on cluster or OCU hourly floors ($100-$700+/month idle). **Amazon S3 Vectors** (`AWS::S3Vectors::VectorBucket` + `AWS::S3Vectors::Index`) brings native float32 cosine/euclidean ANN search and metadata filtering directly into S3 with **$0.00/day idle compute**.

```mermaid
flowchart LR
  Q["Investigator Query + Metadata Filter (status=active, confidentiality=approved_investigator)"] --> FN["Retriever Lambda (Python 3.12)"]
  FN -->|InvokeModel| EMB["Amazon Bedrock Titan Embed v2 (1024-dim)"]
  FN -->|QueryVectors| IDX["Amazon S3 Vectors Index (cosine, float32, TLS-only policy)"]
  IDX -->|"Filtered active protocol excerpts (0 retired / 0 DSMB leaks)"| FN
```

## Positive & Negative Controls

- **Positive control:** Querying `"hepatic panel monitoring Day 14 oral dose"` with `{"status": "active", "confidentiality": "approved_investigator"}` returns `PROT-ONC-301-DOSING` as top-1.
- **Negative control 1 (metadata isolation):** Retired Phase-1 protocol (`PROT-ONC-109-RETIRED`) and unblinded DSMB safety data (`PROT-CARD-204-BIOMARKER`) are excluded by filter even when their keywords match.
- **Negative control 2 (non-filterable metadata key):** Attempting to filter on `excerpt_text` (declared in `MetadataConfiguration.NonFilterableMetadataKeys`) raises an explicit validation error, matching S3 Vectors service semantics.

## Price card (estimate, unmeasured on invoice)

List prices reviewed **2026-12-24** before any free tier or credits.

| Scope | Estimate (USD) | Notes |
| --- | --- | --- |
| Single bounded run | ~0.006 | S3 Vectors PUT/Query (~$0.001) + Bedrock Titan Embed v2 (~$0.002) + Lambda/Logs (~$0.003) |
| Idle day | ~0.00 | Zero always-on vector cluster compute; sub-MB vector storage (~$0.06/GB-month) |
| Persistent charges if not destroyed | ~0.0001/day | Tiny S3 Vectors storage until destroyed |

## Lifecycle commands

```bash
python labs/s3-vectors-rag/scripts/plan.py --run-id VecDemo01
python labs/s3-vectors-rag/scripts/validate.py --run-id VecDemo01 --offline
python labs/s3-vectors-rag/scripts/deploy.py --run-id VecDemo01 --sandbox-confirm yes-sandbox --allowed-account-id <12-digit-id>
python labs/s3-vectors-rag/scripts/destroy.py --run-id VecDemo01 --region us-west-2 --redact
```
