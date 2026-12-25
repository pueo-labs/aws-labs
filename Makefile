PYTHON ?= .venv/bin/python
PYTEST ?= .venv/bin/pytest
RUFF ?= .venv/bin/ruff
LAB ?= s3-vectors-rag
RUN_ID ?= DemoRun01

.PHONY: help setup test audit validate-all matrix radar serve-catalog lab-plan lab-validate

help:
	@echo "AWS Labs Makefile (Zero AWS Spend Offline Defaults)"
	@echo "  make setup          - Create .venv and install offline dev/moto/cfn-lint tools"
	@echo "  make test           - Run full pytest suite (unit, Cedar, Stubber, moto CFN, repo integrity)"
	@echo "  make audit          - Run strict lab-audit, pricing-audit, Cedar proof, and ruff"
	@echo "  make validate-all   - Run --offline validation across all 12 labs"
	@echo "  make matrix         - Regenerate docs/LAB_MATRIX.md from manifests and template digests"
	@echo "  make radar          - Pull live public AWS What's New Data & AI RSS feed (no AWS creds)"
	@echo "  make serve-catalog  - Serve interactive 12-lab browser workbench at http://127.0.0.1:8787"
	@echo "  make lab-plan LAB=<slug> RUN_ID=<id>     - Dry-run plan for a single lab"
	@echo "  make lab-validate LAB=<slug> RUN_ID=<id> - Offline validation for a single lab"

setup:
	python3 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements-dev.txt

test:
	CI=true $(PYTEST) -v

audit:
	$(PYTHON) labs/agentcore-member-services/scripts/prove_policy.py
	$(PYTHON) tools/aws_research.py lab-audit --strict
	$(PYTHON) tools/aws_research.py pricing-audit
	$(RUFF) check shared tools tests labs/*/src labs/*/scripts labs/*/tests

validate-all:
	$(PYTHON) tools/lab_ctl.py validate-all --run-id $(RUN_ID)

matrix:
	$(PYTHON) tools/aws_research.py generate-matrix --out docs/LAB_MATRIX.md

radar:
	$(PYTHON) tools/aws_research.py whats-new --topic data-ai --limit 20

serve-catalog:
	$(PYTHON) tools/lab_ctl.py serve-catalog --port 8787

lab-plan:
	$(PYTHON) labs/$(LAB)/scripts/plan.py --run-id $(RUN_ID)

lab-validate:
	$(PYTHON) labs/$(LAB)/scripts/validate.py --run-id $(RUN_ID) --offline
