# Frugal Pricing Contract & Multi-Meter Notes

1. **Three required scopes in `plan.py`:** `single_run` (exact sum == `total_estimate_usd` <= `target_under`), `idle_day` (`<= $0.05`, ideally `$0.00`), and `persistent_charges_if_not_destroyed`.
2. **Zero free-tier assumptions:** Always quote public on-demand list prices before any free tier or credits; keep `measured: false` (`estimate_unmeasured`) until reconciled against an actual invoice.
3. **Single source of truth:** Derive `excluded_by_default` from `manifest.json["frugal_defaults"]` via `shared/aws_labs_core/lifecycle.py`.
4. **Multi-meter SKUs in `pricing/us-west-2.json`:**
   - **Bedrock Prompt Routing:** `$0.00` routing surcharge; bill routed `nova-lite` vs `nova-pro` token rates.
   - **AgentCore Runtime/Harness:** `$0.0895/vCPU-hr` active + `$0.00945/GB-hr` memory.
   - **S3 Vectors:** `$0.06/GB-mo` storage + `$0.20/GB` PUT + `$0.004/1M` queries.
   - **Clean Rooms:** `$0.06/CRPU-hr` with 32-CRPU x 60s (`$0.032/query`) minimum floor.
