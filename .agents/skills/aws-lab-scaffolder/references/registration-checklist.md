# New Lab Registration Checklist

1. **`pricing/us-west-2.json`:** Ensure every deployed `AWS::*` resource type is registered in `resource_cost_catalog` (with accepted `plan.py` keys) or `control_plane_zero_cost_types`.
2. **`catalog/workbench.js` & `catalog/index.html`:** Add the lab entry, inline SVG enforcement diagram (`ARCH_DIAGRAMS`), interactive positive/negative simulator controls, and category count update.
3. **`docs/LAB_MATRIX.md`:** Regenerate via `python tools/aws_research.py generate-matrix --out docs/LAB_MATRIX.md` (checked for zero diff in CI).
4. **`README.md`, `ROADMAP.md`, `docs/AWS_RADAR.md`:** Add the lab row with matching `singleRunUsd` and `evidence_tier` (`offline_validated`).
5. **Cedar labs only:** Add inline CFN Cedar proof coverage to `tools/prove_all_cedar.py`.
