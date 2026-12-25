"""Repository-wide integrity tests for skills, plugins, research CLI, and all 12 labs."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / ".agents" / "skills"
LABS_DIR = REPO_ROOT / "labs"

SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>What's New with AWS</title>
<item>
  <title>Amazon S3 Vectors adds native float32 cosine indexing in us-west-2</title>
  <link>https://aws.amazon.com/about-aws/whats-new/example-s3-vectors</link>
  <pubDate>Tue, 22 Dec 2026 12:00:00 +0000</pubDate>
  <description>Store and query vector embeddings natively in Amazon S3.</description>
</item>
<item>
  <title>Amazon EC2 adds new bare metal instance region</title>
  <link>https://aws.amazon.com/about-aws/whats-new/example-ec2</link>
  <pubDate>Tue, 22 Dec 2026 11:00:00 +0000</pubDate>
  <description>General compute expansion.</description>
</item>
</channel></rss>
"""


class RepoIntegrityTests(unittest.TestCase):
    def test_at_least_twelve_labs_exist(self) -> None:
        labs = sorted(p.name for p in LABS_DIR.iterdir() if p.is_dir() and not p.name.startswith("."))
        self.assertGreaterEqual(len(labs), 12, f"Expected >= 12 labs, found {len(labs)}: {labs}")

    def test_agent_skills_valid_frontmatter(self) -> None:
        skill_dirs = sorted(p for p in SKILLS_DIR.iterdir() if p.is_dir())
        self.assertGreaterEqual(len(skill_dirs), 7)
        for sdir in skill_dirs:
            skill_md = sdir / "SKILL.md"
            self.assertTrue(skill_md.exists(), f"Missing SKILL.md in {sdir}")
            text = skill_md.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"), f"{skill_md} missing YAML frontmatter")
            fm = yaml.safe_load(text.split("---\n", 2)[1])
            self.assertEqual(fm["name"], sdir.name)
            self.assertGreater(len(fm["description"]), 40)

    def test_plugin_and_mcp_manifests_valid_json(self) -> None:
        for rel in (
            ".claude-plugin/plugin.json",
            ".claude-plugin/marketplace.json",
            ".agents/plugins/aws-labs-research/plugin.json",
            ".mcp.json",
        ):
            data = json.loads((REPO_ROOT / rel).read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict)

    def test_research_cli_whats_new_and_cfn_schema_offline(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as tmp:
            tmp.write(SAMPLE_RSS)
            xml_path = Path(tmp.name)
        try:
            wn = json.loads(
                subprocess.check_output(
                    [sys.executable, str(REPO_ROOT / "tools" / "aws_research.py"), "whats-new", "--offline-xml", str(xml_path)],
                    text=True,
                )
            )
            self.assertEqual(wn["count"], 1)
            self.assertIn("s3 vectors", wn["items"][0]["matched_keywords"])
        finally:
            xml_path.unlink(missing_ok=True)

        sc = json.loads(
            subprocess.check_output(
                [sys.executable, str(REPO_ROOT / "tools" / "aws_research.py"), "cfn-schema", "AWS::DSQL::Cluster"],
                text=True,
            )
        )
        self.assertEqual(sc["typeName"], "AWS::DSQL::Cluster")

    def test_research_cli_lab_audit_and_pricing_audit_pass(self) -> None:
        la = json.loads(
            subprocess.check_output(
                [sys.executable, str(REPO_ROOT / "tools" / "aws_research.py"), "lab-audit", "--strict"],
                text=True,
            )
        )
        self.assertEqual(la["labs_failed"], 0, la)
        self.assertGreaterEqual(la["labs_passed"], 12)

        pa = json.loads(
            subprocess.check_output(
                [sys.executable, str(REPO_ROOT / "tools" / "aws_research.py"), "pricing-audit"],
                text=True,
            )
        )
        self.assertTrue(pa["passed"], pa)

    def test_interactive_workbench_covers_all_twelve_labs_with_zero_external_urls(self) -> None:
        wb_html = (REPO_ROOT / "catalog" / "workbench.html").read_text(encoding="utf-8")
        wb_js = (REPO_ROOT / "catalog" / "workbench.js").read_text(encoding="utf-8")
        self.assertNotIn("https://", wb_html)
        labs = sorted(p.name for p in LABS_DIR.iterdir() if p.is_dir() and not p.name.startswith("."))
        for slug in labs:
            self.assertIn(f'slug: "{slug}"', wb_js, f"Workbench missing lab {slug}")
            self.assertIn(f'"{slug}":', wb_js, f"Workbench SVG diagram missing lab {slug}")

    def test_lab_ctl_list_and_validate_all_offline(self) -> None:
        listed = json.loads(
            subprocess.check_output([sys.executable, str(REPO_ROOT / "tools" / "lab_ctl.py"), "list"], text=True)
        )
        self.assertGreaterEqual(listed["count"], 12)
        validated = json.loads(
            subprocess.check_output(
                [sys.executable, str(REPO_ROOT / "tools" / "lab_ctl.py"), "validate-all", "--run-id", "CtlTest01"],
                text=True,
            )
        )
        self.assertTrue(validated["all_passed"], validated)
        self.assertGreaterEqual(len(validated["labs"]), 12)

    def test_scaffold_command_generates_audit_passing_lab(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.check_output(
                [
                    sys.executable,
                    str(REPO_ROOT / "tools" / "aws_research.py"),
                    "scaffold",
                    "s3-metadata-audit",
                    "--title",
                    "S3 Metadata Governance Audit",
                    "--industry",
                    "Media Archiving",
                    "--services",
                    "Amazon S3 Metadata,AWS Lambda",
                    "--out-dir",
                    tmp,
                ],
                text=True,
            )
            audit = json.loads(
                subprocess.check_output(
                    [sys.executable, str(REPO_ROOT / "tools" / "aws_research.py"), "lab-audit", "--labs-dir", tmp, "--strict"],
                    text=True,
                )
            )
            self.assertEqual(audit["labs_passed"], 1, audit)
            val = json.loads(
                subprocess.check_output(
                    [sys.executable, str(Path(tmp) / "s3-metadata-audit" / "scripts" / "validate.py"), "--run-id", "Scaf01", "--offline"],
                    text=True,
                )
            )
            self.assertTrue(val["summary"]["passed"], val)


if __name__ == "__main__":
    unittest.main()
