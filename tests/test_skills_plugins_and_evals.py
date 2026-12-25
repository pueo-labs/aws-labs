"""CI-enforced agentskills.io compliance, trigger selection evals, execution evals & 10-tool MCP tests."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / ".agents" / "skills"
EVALS_PATH = SKILLS_DIR / "evals.json"
NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")


def _parse_frontmatter(skill_md: Path) -> tuple[dict[str, str], str]:
    text = skill_md.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{skill_md} missing YAML frontmatter"
    _, fm_raw, body = text.split("---\n", 2)
    # Parse simple name/description YAML fields cleanly via PyYAML
    import yaml

    fm = yaml.safe_load(fm_raw)
    assert isinstance(fm, dict)
    return {k: str(v) for k, v in fm.items()}, body


def _tokenize(text: str) -> set[str]:
    stop = {"the", "and", "for", "with", "use", "when", "not", "our", "this", "from", "into", "that", "are", "all", "only", "new", "run"}
    return {t for t in re.findall(r"[a-z0-9_:-]{3,}", text.lower()) if t not in stop}


def test_all_seven_skills_follow_agentskills_progressive_disclosure_standard() -> None:
    evals = json.loads(EVALS_PATH.read_text(encoding="utf-8"))
    eval_map = {s["name"]: s for s in evals["skills"]}
    assert len(eval_map) == 7

    skill_dirs = sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir() and not p.name.startswith("."))
    assert {p.name for p in skill_dirs} == set(eval_map.keys())

    for sdir in skill_dirs:
        smd = sdir / "SKILL.md"
        assert smd.exists()
        raw = smd.read_text(encoding="utf-8")
        assert "\u2014" not in raw and "\u2013" not in raw, f"Em/en-dash in {smd}"
        assert len(raw.splitlines()) <= 250, f"{smd} should stay lean (<250 lines) for progressive disclosure"

        fm, body = _parse_frontmatter(smd)
        assert fm["name"] == sdir.name
        assert NAME_RE.match(fm["name"])
        desc = fm["description"]
        assert 40 <= len(desc) <= 1024
        assert "use when" in desc.lower(), f"{sdir.name} description should include explicit 'Use when' trigger clause"
        assert "do not use" in desc.lower(), f"{sdir.name} description should include explicit 'Do not use' negative boundary"

        # Verify all required references exist (shallow 1-level-deep) and are linked from SKILL.md
        for ref_rel in eval_map[sdir.name]["required_references"]:
            ref_file = sdir / ref_rel
            assert ref_file.is_file(), f"Missing reference file {ref_file}"
            assert ref_rel in body, f"{smd} does not link {ref_rel}"
            ref_text = ref_file.read_text(encoding="utf-8")
            assert "\u2014" not in ref_text and "\u2013" not in ref_text


def test_plugin_manifests_v2_register_all_seven_skills() -> None:
    ag_plugin = json.loads((REPO_ROOT / ".agents" / "plugins" / "aws-labs-research" / "plugin.json").read_text(encoding="utf-8"))
    assert ag_plugin["version"] == "2.0.0"
    assert len(ag_plugin["skills"]) == 7
    for rel in ag_plugin["skills"]:
        target = (REPO_ROOT / ".agents" / "plugins" / "aws-labs-research" / rel / "SKILL.md").resolve()
        assert target.is_file(), f"Broken plugin skill path: {rel}"

    cc_plugin = json.loads((REPO_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert cc_plugin["version"] == "2.0.0"
    mk = json.loads((REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert mk["metadata"]["version"] == "2.0.0"


def test_skill_selection_trigger_disambiguation_evals() -> None:
    """Verify every skill's positive trigger queries score higher than its negative queries."""
    evals = json.loads(EVALS_PATH.read_text(encoding="utf-8"))
    skill_tokens: dict[str, set[str]] = {}
    for entry in evals["skills"]:
        fm, _ = _parse_frontmatter(SKILLS_DIR / entry["name"] / "SKILL.md")
        # Strip the "Do not use..." tail when building positive discovery tokens
        pos_desc = re.split(r"do not use", fm["description"], flags=re.IGNORECASE)[0]
        skill_tokens[entry["name"]] = _tokenize(entry["name"].replace("-", " ") + " " + pos_desc)

    for entry in evals["skills"]:
        name = entry["name"]
        pos_overlap = [len(_tokenize(q) & skill_tokens[name]) for q in entry["should_trigger"]]
        assert all(score >= 2 for score in pos_overlap), f"Weak trigger signal for {name}: {pos_overlap}"
        for neg_q in entry["should_not_trigger"]:
            neg_toks = _tokenize(neg_q)
            self_score = len(neg_toks & skill_tokens[name])
            best_other = max(len(neg_toks & toks) for other, toks in skill_tokens.items() if other != name)
            assert best_other >= self_score, f"Negative query '{neg_q}' matched {name} ({self_score}) more than any sibling ({best_other})"


def test_skill_execution_evals_and_ten_tool_mcp_server() -> None:
    """Execute every skill's backing CLI command and verify all 10 MCP tools over stdio."""
    evals = json.loads(EVALS_PATH.read_text(encoding="utf-8"))
    for entry in evals["skills"]:
        cmd = [sys.executable, str(REPO_ROOT / entry["backing_command"][0]), *entry["backing_command"][1:]]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
        assert proc.stdout.strip().startswith("{")

    # Verify all 10 MCP tools including the 4 new Docs, WAF/TCO, Cedar, and Radar/Drift tools
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "aws_docs_and_regional_check", "arguments": {"action": "regional-matrix", "query": "AWS::S3Vectors::Index"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "aws_docs_and_regional_check", "arguments": {"action": "api-ref", "query": "s3tables", "operation": "PutRows"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "aws_waf_tco_advisor", "arguments": {"pattern": "vector_rag", "monthly_requests": 1000000, "corpus_gb": 20}},
        },
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "aws_cedar_prove_all", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "aws_radar_diff_and_price_drift", "arguments": {}}},
    ]
    stdin_payload = "\n".join(json.dumps(m) for m in msgs) + "\n"
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "aws_labs_mcp.py")],
        input=stdin_payload,
        capture_output=True,
        text=True,
        check=True,
    )
    by_id = {r["id"]: r for r in (json.loads(line) for line in proc.stdout.splitlines() if line.strip())}
    tools = {t["name"] for t in by_id[2]["result"]["tools"]}
    assert len(tools) == 10
    for req_id in (3, 4, 5, 6, 7):
        assert by_id[req_id]["result"]["isError"] is False, by_id[req_id]

    tco_data = json.loads(by_id[5]["result"]["content"][0]["text"])
    assert tco_data["estimated_savings_pct"] > 90.0
    cedar_data = json.loads(by_id[6]["result"]["content"][0]["text"])
    assert cedar_data["data"]["all_verified"] is True
    assert cedar_data["data"]["cedar_labs_proved"] == 4
