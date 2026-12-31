PYTHON ?= .venv/bin/python
PYTEST ?= .venv/bin/pytest
RUFF ?= .venv/bin/ruff
LAB ?= s3-vectors-rag
RUN_ID ?= DemoRun01

.PHONY: help setup test audit redteam graph advisor budgets validate-all matrix radar serve-catalog mcp lab-plan lab-validate

help:
	@echo "AWS Labs Makefile (Zero AWS Spend Offline Defaults)"
	@echo "  make setup          - Create .venv and install offline dev/moto/cfn-lint tools"
	@echo "  make test           - Run full pytest suite (unit, Cedar, Red-Team, Stubber, moto CFN, 13-tool MCP, Studio API)"
	@echo "  make audit          - Run First-Try CFN auditor, 14-rule WAF gate, 76-vector Red-Team, 5-lab Cedar proofs, ruff"
	@echo "  make redteam        - Run 76-vector Adversarial Red-Team & Chaos Resilience Suite"
	@echo "  make graph LAB=<slug> - Extract real CloudFormation dependency graph & billable nodes"
	@echo "  make advisor        - Run Guided AWS Data & AI Architecture Decision Advisor"
	@echo "  make budgets        - Regenerate docs/SANDBOX_BUDGET_GUIDE.md (10m smoke, 1h demo, 1d workshop)"
	@echo "  make validate-all   - Run --offline validation across all 23 labs"
	@echo "  make matrix         - Regenerate docs/LAB_MATRIX.md from manifests and template digests"
	@echo "  make radar          - Pull live public AWS What's New Data & AI RSS feed (no AWS creds)"
	@echo "  make serve-catalog  - Serve Live Local Python Architecture Studio at http://127.0.0.1:8787"
	@echo "  make mcp            - Start zero-credential stdio MCP server (tools/aws_labs_mcp.py)"
	@echo "  make lab-plan LAB=<slug> RUN_ID=<id>     - Dry-run plan for a single lab"
	@echo "  make lab-validate LAB=<slug> RUN_ID=<id> - Offline validation for a single lab"

setup:
	python3 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements-dev.txt

test:
	CI=true $(PYTEST) -v

audit:
	$(PYTHON) tools/cfn_deployability_audit.py
	$(PYTHON) tools/prove_all_cedar.py
	$(PYTHON) tools/redteam_suite.py
	$(PYTHON) tools/policy_gate.py --strict
	$(PYTHON) tools/aws_research.py lab-audit --strict
	$(PYTHON) tools/aws_research.py pricing-audit
	$(PYTHON) tools/aws_research.py price-drift
	$(PYTHON) tools/aws_research.py claim-audit
	$(PYTHON) tools/plugin_verify.py verify-manifests
	$(PYTHON) tools/plugin_verify.py verify-bundle
	$(RUFF) check shared tools tests labs/*/src labs/*/scripts labs/*/tests

redteam:
	$(PYTHON) tools/redteam_suite.py

graph:
	$(PYTHON) tools/cfn_graph.py $(LAB)

advisor:
	$(PYTHON) tools/architecture_advisor.py --use-case regulated_copilot

budgets:
	$(PYTHON) tools/budget_planner.py --markdown docs/SANDBOX_BUDGET_GUIDE.md

validate-all:
	$(PYTHON) tools/lab_ctl.py validate-all --run-id $(RUN_ID)

matrix:
	$(PYTHON) tools/aws_research.py generate-matrix --out docs/LAB_MATRIX.md

radar:
	$(PYTHON) tools/aws_research.py whats-new --topic data-ai --limit 20

serve-catalog:
	$(PYTHON) tools/lab_ctl.py serve-catalog --port 8787

mcp:
	$(PYTHON) tools/aws_labs_mcp.py

lab-plan:
	$(PYTHON) labs/$(LAB)/scripts/plan.py --run-id $(RUN_ID)

lab-validate:
	$(PYTHON) labs/$(LAB)/scripts/validate.py --run-id $(RUN_ID) --offline
