---
name: aws-lab-scaffolder
description: >-
  Scaffolds and validates a new industry-grounded AWS Data and AI prototype lab
  with CloudFormation IaC, synthetic fixtures, local offline validation engine,
  plan/deploy/validate/destroy scripts, and catalog integration. Use when asked
  to add a new AWS service prototype or reference lab to aws-labs.
---

# AWS Lab Scaffolder

Use this skill when building a new prototype lab under `labs/<slug>/`.

## Required Lab Layout

```text
labs/<slug>/
├── README.md                 # Scenario, architecture Mermaid diagram, tour, price card, lifecycle
├── manifest.json             # Metadata, aws_services, industry, frugal_defaults, price_snapshot_date
├── infra/
│   └── template.yaml         # Schema-verified CloudFormation template (cfn-lint clean)
├── src/                      # Real application / Lambda / policy / engine code
├── fixtures/                 # 100% fictional synthetic industry data (zero real PII)
├── scripts/
│   ├── plan.py               # Dry-run plan + template sha256 + price card
│   ├── deploy.py             # Sandbox-confirm + 12-digit allowlist + early inventory write
│   ├── validate.py           # Strict --offline vs live mode; positive + negative controls
│   └── destroy.py            # Stack fallback + unknown != clean verification
└── tests/
    └── test_lab.py           # Offline unit, template cfn-lint, mutant, and lifecycle tests
```

## Build & Verification Checklist

1. Inspect schemas first with `python tools/aws_research.py cfn-schema <Type>`.
2. Reuse `shared/aws_labs_core/` for lifecycle helpers, redaction, inventory writes, and `verify_clean` classification so every lab inherits hardened teardown and receipt semantics.
3. Implement at least one **positive control** and one **deliberate negative control** in `src/` and `scripts/validate.py --offline`.
4. Register the lab in `catalog/index.html` and `docs/LABS.md`.
5. Run:
   ```bash
   python tools/aws_research.py lab-audit --strict
   python tools/aws_research.py pricing-audit
   pytest -q
   ```
