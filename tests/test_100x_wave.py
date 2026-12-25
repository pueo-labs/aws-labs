"""Tests for CFN Resource Graph, 56-Vector Red-Team Suite, Guided Architecture Advisor, Studio APIs & 13-Tool MCP."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
LABS_DIR = REPO_ROOT / "labs"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.architecture_advisor import DECISION_PATTERNS, advise_architecture  # noqa: E402
from tools.cfn_graph import build_cfn_graph  # noqa: E402
from tools.lab_ctl import create_studio_server  # noqa: E402
from tools.redteam_suite import run_redteam_suite  # noqa: E402


def test_cfn_dependency_graph_covers_all_23_labs_with_billable_annotations() -> None:
    templates = sorted(LABS_DIR.glob("*/infra/template.yaml"))
    assert len(templates) == 23
    for tpl in templates:
        graph = build_cfn_graph(tpl)
        assert graph["node_count"] >= 4, f"{tpl} has too few nodes"
        assert graph["edge_count"] >= 1, f"{tpl} missing dependency edges"
        assert graph["billable_node_count"] >= 1, f"{tpl} missing billable resource annotations"
        node_ids = {n["id"] for n in graph["nodes"]}
        for edge in graph["edges"]:
            assert edge["source"] in node_ids
            assert edge["target"] in node_ids


def test_adversarial_redteam_and_chaos_suite_defends_all_vectors() -> None:
    report = run_redteam_suite()
    assert report["aws_spend_usd"] == 0.0
    assert report["total_vectors"] >= 76
    assert report["failed_count"] == 0
    assert report["defense_rate_pct"] == 100.0
    assert report["all_defended"] is True

    # Verify lab-level filtering works cleanly
    scoped = run_redteam_suite(lab_filter="regulated-claims-copilot")
    assert scoped["total_vectors"] == 6
    assert scoped["all_defended"] is True


def test_architecture_advisor_covers_all_patterns_and_contextual_addons() -> None:
    assert len(DECISION_PATTERNS) == 8
    for pattern_key in DECISION_PATTERNS:
        rec = advise_architecture(
            use_case=pattern_key,
            monthly_requests=250_000,
            corpus_gb=25.0,
            compliance_strict=True,
            hitl_hours=12.0,
        )
        assert rec["use_case"] == pattern_key
        assert (LABS_DIR / rec["primary_lab"] / "infra" / "template.yaml").exists()
        assert len(rec["recommended_stack"]) >= 2
        assert len(rec["why_not_alternatives"]) >= 1
        assert rec["monthly_tco_estimate"]["free_tier_assumed"] is False
        assert rec["monthly_tco_estimate"]["estimated_savings_pct"] > 0.0

    # Non-durable primary lab with HITL hours gets Lambda Durable add-on
    rag_hitl = advise_architecture(use_case="rag_vector_search", hitl_hours=4.0, compliance_strict=True)
    assert any("lambda-durable-agent" in a for a in rag_hitl["contextual_addons"])
    assert any("s3-metadata-governance" in a for a in rag_hitl["contextual_addons"])


def test_studio_server_graph_redteam_and_advisor_endpoints() -> None:
    server = create_studio_server("127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base}/api/lab/regulated-claims-copilot/graph", timeout=5) as resp:
            assert resp.status == 200
            graph = json.loads(resp.read().decode("utf-8"))
        assert graph["node_count"] == 25
        assert graph["edge_count"] == 49

        req_rt = urllib.request.Request(
            f"{base}/api/redteam",
            data=json.dumps({"lab": "s3-vectors-rag"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_rt, timeout=10) as resp:
            assert resp.status == 200
            rt = json.loads(resp.read().decode("utf-8"))
        assert rt["all_defended"] is True
        assert rt["total_vectors"] == 3

        req_adv = urllib.request.Request(
            f"{base}/api/advisor",
            data=json.dumps({"use_case": "serverless_ledger_sql", "hitl_hours": 6, "compliance_strict": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_adv, timeout=5) as resp:
            assert resp.status == 200
            adv = json.loads(resp.read().decode("utf-8"))
        assert adv["primary_lab"] == "aurora-dsql-ledger"
        assert len(adv["contextual_addons"]) == 2

        with urllib.request.urlopen(f"{base}/api/lab/regulated-claims-copilot/budget", timeout=10) as resp:
            assert resp.status == 200
            bud = json.loads(resp.read().decode("utf-8"))
        assert bud["smoke_10m_usd"] < bud["live_demo_1h_usd"] < bud["workshop_1d_usd"]
        assert bud["recommended_1d_budget_cap_usd"] >= 1.0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_mcp_server_exposes_13_tools_including_graph_redteam_and_advisor() -> None:
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "aws_cfn_dependency_graph", "arguments": {"lab": "regulated-claims-copilot"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "aws_redteam_run", "arguments": {"lab": "agentcore"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "aws_architecture_advisor", "arguments": {"use_case": "lakehouse_iceberg", "hitl_hours": 2}},
        },
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "aws_cfn_dependency_graph", "arguments": {"lab": "../tools"}},
        },
    ]
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "aws_labs_mcp.py")],
        input="\n".join(json.dumps(m) for m in msgs) + "\n",
        capture_output=True,
        text=True,
        check=True,
    )
    by_id = {r["id"]: r for r in (json.loads(line) for line in proc.stdout.splitlines() if line.strip())}
    tools = {t["name"] for t in by_id[2]["result"]["tools"]}
    assert len(tools) == 13
    assert {"aws_cfn_dependency_graph", "aws_redteam_run", "aws_architecture_advisor"}.issubset(tools)

    for req_id in (3, 4, 5):
        assert by_id[req_id]["result"]["isError"] is False, by_id[req_id]
    # Traversal must be rejected cleanly
    assert by_id[6]["result"]["isError"] is True

    g_data = json.loads(by_id[3]["result"]["content"][0]["text"])
    assert g_data["node_count"] == 25
    rt_data = json.loads(by_id[4]["result"]["content"][0]["text"])
    assert rt_data["all_defended"] is True and rt_data["total_vectors"] == 5
    adv_data = json.loads(by_id[5]["result"]["content"][0]["text"])
    assert adv_data["primary_lab"] == "s3-tables-lakehouse"


def test_devcontainer_and_pages_workflow_are_valid() -> None:
    dc = json.loads((REPO_ROOT / ".devcontainer" / "devcontainer.json").read_text(encoding="utf-8"))
    assert 8787 in dc["forwardPorts"]
    assert dc["remoteEnv"]["AWS_EC2_METADATA_DISABLED"] == "true"

    pages_yml = (REPO_ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch:" in pages_yml
    assert "deploy-pages" in pages_yml


def test_cfn_first_try_deployability_auditor_passes_all_26_templates_and_catches_traps(tmp_path: Path) -> None:
    from tools.cfn_deployability_audit import audit_all_templates, audit_template

    full = audit_all_templates()
    assert full["templates_checked"] == 26
    assert full["passed"] is True, full["findings"]

    # Mutant template containing 4 real deploy-time traps
    bad_tpl = tmp_path / "bad.yaml"
    bad_tpl.write_text(
        """AWSTemplateFormatVersion: "2010-09-09"
Parameters:
  RunId:
    Type: String
    AllowedPattern: "^[A-Z]{4}$"
    Default: "bad123"
Resources:
  BadRole:
    Type: AWS::IAM::Role
    Properties:
      RoleName: WrongKbRoleName
      Policies:
        - PolicyName: BadS3TablesAction
          PolicyDocument:
            Statement:
              - Effect: Allow
                Action: s3tables:PutRows
                Resource: !Sub "arn:aws:s3tables:${AWS::Region}:${AWS::AccountId}:bucket/${TypoParam}"
  BadKb:
    Type: AWS::Bedrock::KnowledgeBase
    Properties:
      Name: bad
      RoleArn: !GetAtt BadRole.Arn
      KnowledgeBaseConfiguration:
        Type: VECTOR
  BadEval:
    Type: AWS::BedrockAgentCore::OnlineEvaluationConfig
    Properties:
      OnlineEvaluationConfigName: bad
      Evaluators:
        - EvaluatorId: !Ref BadRole
""",
        encoding="utf-8",
    )
    checks = {f["check"] for f in audit_template(bad_tpl)}
    assert {
        "PARAM_DEFAULT_PATTERN",
        "SUB_UNRESOLVED_VARIABLE",
        "BEDROCK_KB_ROLE_PREFIX",
        "ONLINE_EVAL_REF_VS_GETATT",
        "INVALID_S3TABLES_IAM_ACTION",
    }.issubset(checks)


def test_sandbox_budget_planner_covers_all_23_labs_and_flags_kinesis_clock() -> None:
    from tools.budget_planner import build_all_budgets

    report = build_all_budgets()
    assert report["free_tier_assumed"] is False
    assert len(report["labs"]) == 23
    by_slug = {x["slug"]: x for x in report["labs"]}
    for lab in report["labs"]:
        assert lab["smoke_10m_usd"] <= lab["live_demo_1h_usd"] <= lab["workshop_1d_usd"]
        assert lab["recommended_1d_budget_cap_usd"] >= lab["workshop_1d_usd"]
    # Kinesis ON_DEMAND hourly clock ($0.04/hr = $0.96/24h) must be flagged explicitly
    assert by_slug["dsql-cdc-iceberg-stream"]["hourly_clock_warning"] is True
    assert by_slug["dsql-cdc-iceberg-stream"]["idle_24h_if_forgotten_usd"] >= 0.95
    assert by_slug["agentcore"]["hourly_clock_warning"] is False
