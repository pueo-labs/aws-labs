#!/usr/bin/env python3
"""Write RADAR_SUMMARY.md from weekly radar JSON artifacts ($0 AWS spend)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def write_summary(artifact_dir: Path) -> Path:
    wn = json.loads((artifact_dir / "whats-new-data-ai.json").read_text(encoding="utf-8"))
    cov = json.loads((artifact_dir / "cfn-coverage.json").read_text(encoding="utf-8"))
    pd = json.loads((artifact_dir / "price-drift.json").read_text(encoding="utf-8"))

    lines = [
        f"# Weekly AWS Data & AI Radar ({wn['fetched_at'][:10]})",
        "",
        (
            f"- **Flagship CFN Data & AI Coverage:** {cov['covered_count']} / "
            f"{cov['focus_cfn_total']} ({cov['coverage_pct']}%) across `{pd['lab_count']}` labs"
        ),
        (
            f"- **Pricing Catalog Freshness:** `{pd['snapshot_date']}` "
            f"(age {pd['age_days']}d / max {pd['max_age_days']}d, passed=`{pd['passed']}`)"
        ),
        "",
        "## Recent AWS What's New Data & AI Launches",
        "",
    ]
    for item in wn["items"][:15]:
        kws = ", ".join(item["matched_keywords"])
        lines.append(
            f"- **{item['pub_date']}** - [{item['title']}]({item['link']}) (`{kws}`)"
        )
    lines.extend(["", "## Top Uncovered Flagship CFN Types (Next Lab Candidates)", ""])
    for t in cov["uncovered_candidates"][:20]:
        lines.append(f"- `{t}`")

    out = artifact_dir / "RADAR_SUMMARY.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--artifact-dir",
        type=Path,
        default=Path("radar_artifacts"),
        help="Directory containing radar JSON inputs (default: radar_artifacts)",
    )
    args = parser.parse_args()
    write_summary(args.artifact_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
