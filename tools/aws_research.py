#!/usr/bin/env python3
"""Zero-credential AWS Data & AI research, schema, pricing, and lab audit CLI.

Powers the repo-local Agent Skills in `.agents/skills/` without requiring an AWS
account or incurring any cloud spend. Uses only Python stdlib + local cfn-lint
schemas + public AWS RSS/pricing feeds when explicitly requested.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
LABS_DIR = REPO_ROOT / "labs"

WHATS_NEW_RSS_URL = "https://aws.amazon.com/about-aws/whats-new/recent/feed/"
BULK_PRICING_INDEX_URL = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json"

DATA_AI_KEYWORDS = (
    "bedrock",
    "agentcore",
    "nova",
    "sagemaker",
    "s3 vectors",
    "s3 tables",
    "s3 metadata",
    "aurora dsql",
    "dsql",
    "athena",
    "glue",
    "iceberg",
    "lake formation",
    "datazone",
    "clean rooms",
    "automated reasoning",
    "data automation",
    "guardrail",
    "knowledge base",
    "durable function",
    "strands",
    "kiro",
    "mcp",
    "vector",
    "prompt router",
    "inference profile",
    "kinesis",
    "eventbridge pipes",
    "step functions",
    "redshift",
    "opensearch",
)

FREE_TIER_CLAIM_RE = re.compile(
    r"(?<!no )(?<!before any )(?<!without )\b(?:covered by(?: the)? free[- ]tier|using(?: the)? free[- ]tier|under(?: the)? free[- ]tier|0-cost at 1|zero-cost tier|always free)\b",
    re.IGNORECASE,
)
ACCOUNT_ID_RE = re.compile(r"arn:aws[^:]*:[^:]*:[^:]*:(\d{12}):")
ALLOWED_EXAMPLE_ACCOUNTS = {"123456789012", "111122223333", "000000000000", "999999999999"}


def parse_whats_new_rss(xml_text: str, *, topic: str = "data-ai", limit: int = 20) -> list[dict[str, Any]]:
    """Parse AWS What's New RSS XML and filter by Data & AI relevance."""
    root = ET.fromstring(xml_text)
    items: list[dict[str, Any]] = []
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        desc = re.sub(r"<[^>]+>", " ", (item.findtext("description") or "")).strip()
        desc = re.sub(r"\s+", " ", desc)
        haystack = f"{title} {desc}".lower()
        matched_keywords = sorted({kw for kw in DATA_AI_KEYWORDS if kw in haystack})
        if topic == "data-ai" and not matched_keywords:
            continue
        items.append(
            {
                "title": title,
                "link": link,
                "pub_date": pub_date,
                "matched_keywords": matched_keywords,
                "summary": desc[:260] + ("..." if len(desc) > 260 else ""),
            }
        )
        if len(items) >= limit:
            break
    return items


def cmd_whats_new(args: argparse.Namespace) -> int:
    if args.offline_xml:
        xml_text = Path(args.offline_xml).read_text(encoding="utf-8")
        source = str(args.offline_xml)
    else:
        req = urllib.request.Request(
            WHATS_NEW_RSS_URL,
            headers={"User-Agent": "aws-labs-research-cli/1.0"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310
            xml_text = resp.read().decode("utf-8", errors="replace")
        source = WHATS_NEW_RSS_URL
    items = parse_whats_new_rss(xml_text, topic=args.topic, limit=args.limit)
    out = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "topic": args.topic,
        "count": len(items),
        "items": items,
    }
    print(json.dumps(out, indent=2))
    return 0


def cmd_cfn_schema(args: argparse.Namespace) -> int:
    try:
        from cfnlint.schema.manager import PROVIDER_SCHEMA_MANAGER
    except ImportError as exc:
        print(f"ERROR: cfn-lint is required for cfn-schema ({exc})", file=sys.stderr)
        return 2

    region = args.region
    if args.search:
        prefix = args.search.lower()
        matches = [
            t
            for t in sorted(PROVIDER_SCHEMA_MANAGER.get_resource_types(region))
            if prefix in t.lower()
        ]
        print(json.dumps({"region": region, "query": args.search, "count": len(matches), "types": matches}, indent=2))
        return 0

    if not args.resource_type:
        print("ERROR: provide a ResourceType (e.g. AWS::S3Vectors::Index) or --search <prefix>", file=sys.stderr)
        return 2

    schema = PROVIDER_SCHEMA_MANAGER.get_resource_schema(region, args.resource_type).schema
    if args.full:
        print(json.dumps(schema, indent=2))
        return 0

    summary = {
        "region": region,
        "typeName": schema.get("typeName", args.resource_type),
        "description": schema.get("description", ""),
        "required": schema.get("required", []),
        "readOnlyProperties": schema.get("readOnlyProperties", []),
        "primaryIdentifier": schema.get("primaryIdentifier", []),
        "properties": {
            k: {
                "type": v.get("type") or v.get("$ref") or "complex",
                "enum": v.get("enum"),
                "pattern": v.get("pattern"),
                "description": (v.get("description") or "")[:140],
            }
            for k, v in sorted(schema.get("properties", {}).items())
        },
    }
    print(json.dumps(summary, indent=2))
    return 0


def cmd_pricing_fetch(args: argparse.Namespace) -> int:
    url = BULK_PRICING_INDEX_URL
    req = urllib.request.Request(url, headers={"User-Agent": "aws-labs-research-cli/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310
        index = json.loads(resp.read().decode("utf-8"))
    offers = index.get("offers", {})
    query = (args.service or "").lower()
    matched = {
        code: {
            "offerCode": info.get("offerCode"),
            "currentVersionUrl": f"https://pricing.us-east-1.amazonaws.com{info.get('currentVersionUrl', '')}",
            "currentRegionIndexUrl": f"https://pricing.us-east-1.amazonaws.com{info.get('currentRegionIndexUrl', '')}",
        }
        for code, info in sorted(offers.items())
        if not query or query in code.lower()
    }
    print(
        json.dumps(
            {
                "publicationDate": index.get("publicationDate"),
                "query": args.service or "*",
                "count": len(matched),
                "offers": dict(list(matched.items())[: args.limit]),
            },
            indent=2,
        )
    )
    return 0


def audit_lab_dir(lab_dir: Path) -> dict[str, Any]:
    """Audit a single lab directory against aws-labs quality and frugality rules."""
    findings: list[str] = []
    warnings: list[str] = []
    manifest_path = lab_dir / "manifest.json"
    template_path = lab_dir / "infra" / "template.yaml"
    readme_path = lab_dir / "README.md"

    result: dict[str, Any] = {
        "slug": lab_dir.name,
        "has_manifest": manifest_path.exists(),
        "has_template": template_path.exists(),
        "has_readme": readme_path.exists(),
        "template_digest_sha256": None,
        "findings": findings,
        "warnings": warnings,
        "ok": True,
    }

    if not manifest_path.exists():
        findings.append("Missing manifest.json")
    else:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        result["version"] = manifest.get("version")
        result["status"] = manifest.get("status")
        result["evidence_tier"] = manifest.get("evidence_tier")
        result["industry"] = manifest.get("industry") or manifest.get("scenario")
        result["services"] = manifest.get("aws_services", [])
        result["price_snapshot_date"] = manifest.get("price_snapshot_date")
        for req_key in ("slug", "title", "version", "status", "price_snapshot_date", "estimate_target_usd", "frugal_defaults"):
            if req_key not in manifest:
                findings.append(f"manifest.json missing required key: {req_key}")
        frugal = manifest.get("frugal_defaults", {})
        if frugal.get("nat_gateway") is True:
            findings.append("frugal_defaults.nat_gateway must be false")
        if frugal.get("provisioned_capacity") is True:
            findings.append("frugal_defaults.provisioned_capacity must be false")

    if not template_path.exists():
        findings.append("Missing infra/template.yaml")
    else:
        raw_tpl = template_path.read_text(encoding="utf-8")
        result["template_digest_sha256"] = hashlib.sha256(template_path.read_bytes()).hexdigest()
        if "\u2014" in raw_tpl or "\u2013" in raw_tpl:
            findings.append("infra/template.yaml contains forbidden em-dash or en-dash")
        for match in ACCOUNT_ID_RE.finditer(raw_tpl):
            if match.group(1) not in ALLOWED_EXAMPLE_ACCOUNTS:
                findings.append(f"Potential real AWS account ID in template: *{match.group(1)[-4:]}")
        if "AWS::EC2::NatGateway" in raw_tpl:
            findings.append("Template declares AWS::EC2::NatGateway (violates frugal defaults)")
        if "SandboxConfirm" not in raw_tpl:
            findings.append("Template missing SandboxConfirm parameter guard")

        # Run cfn-lint with standard parameters using current Python interpreter
        cfn_cmd = [
            sys.executable,
            "-c",
            "import sys; from cfnlint.runner import main; sys.exit(main())",
            str(template_path),
            "--regions",
            "us-west-2",
            "--parameters",
            "RunId=AuditRun01",
            "SandboxConfirm=yes-sandbox",
        ]
        if "CallerPrincipalArn:" in raw_tpl:
            cfn_cmd.append("CallerPrincipalArn=arn:aws:iam::123456789012:role/SandboxOperator")
        proc = subprocess.run(cfn_cmd, capture_output=True, text=True, check=False)
        combined = (proc.stdout + "\n" + proc.stderr).strip()
        hard = [
            line
            for line in combined.splitlines()
            if re.search(r"\b(E\d{4}|W1031)\b", line)
        ]
        if hard:
            findings.append(f"cfn-lint failed ({len(hard)} issues): {hard[0]}")

    if readme_path.exists():
        readme_text = readme_path.read_text(encoding="utf-8")
        if FREE_TIER_CLAIM_RE.search(readme_text):
            findings.append("README.md contains free-tier assumption wording (forbidden by LIFECYCLE.md)")

    # Check standard lifecycle scripts
    for script in ("plan.py", "deploy.py", "validate.py", "destroy.py"):
        if not (lab_dir / "scripts" / script).exists():
            findings.append(f"Missing scripts/{script}")

    result["ok"] = len(findings) == 0
    return result


def cmd_lab_audit(args: argparse.Namespace) -> int:
    labs_root = Path(args.labs_dir)
    lab_dirs = sorted(p for p in labs_root.iterdir() if p.is_dir() and not p.name.startswith("."))
    reports = [audit_lab_dir(d) for d in lab_dirs]
    passed = sum(1 for r in reports if r["ok"])
    summary = {
        "audited_at": datetime.now(timezone.utc).isoformat(),
        "labs_total": len(reports),
        "labs_passed": passed,
        "labs_failed": len(reports) - passed,
        "reports": reports,
    }
    print(json.dumps(summary, indent=2))
    if args.strict and passed != len(reports):
        return 1
    return 0


def cmd_pricing_audit(args: argparse.Namespace) -> int:
    labs_root = Path(args.labs_dir)
    lab_dirs = sorted(p for p in labs_root.iterdir() if p.is_dir() and not p.name.startswith("."))
    cards: list[dict[str, Any]] = []
    issues: list[str] = []

    for d in lab_dirs:
        plan_script = d / "scripts" / "plan.py"
        if not plan_script.exists():
            issues.append(f"{d.name}: missing scripts/plan.py")
            continue
        proc = subprocess.run(
            [sys.executable, str(plan_script), "--run-id", "PriceAudit01"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            issues.append(f"{d.name}: plan.py failed ({proc.stderr.strip()[:120]})")
            continue
        plan = json.loads(proc.stdout)
        pc = plan.get("price_card", {})
        blob = json.dumps(pc)
        if FREE_TIER_CLAIM_RE.search(blob):
            issues.append(f"{d.name}: price_card assumes free tier")
        single_total = (pc.get("single_run") or {}).get("total_estimate_usd")
        idle = (pc.get("idle_day") or {}).get("estimate_usd")
        cards.append(
            {
                "slug": d.name,
                "price_date": pc.get("date"),
                "measured": pc.get("measured"),
                "single_run_estimate_usd": single_total,
                "idle_day_estimate_usd": idle,
                "target_under_usd": pc.get("target_under"),
            }
        )
        if idle is not None and float(idle) > 0.05:
            issues.append(f"{d.name}: idle_day estimate ${idle} exceeds frugal threshold ($0.05)")

    print(
        json.dumps(
            {
                "audited_at": datetime.now(timezone.utc).isoformat(),
                "lab_count": len(cards),
                "issues": issues,
                "passed": len(issues) == 0,
                "price_cards": cards,
            },
            indent=2,
        )
    )
    return 0 if not issues else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Zero-AWS-spend research, schema introspection, pricing, and lab audit CLI."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_wn = sub.add_parser("whats-new", help="Scan AWS What's New RSS for Data & AI launches")
    p_wn.add_argument("--topic", choices=("data-ai", "all"), default="data-ai")
    p_wn.add_argument("--limit", type=int, default=20)
    p_wn.add_argument("--offline-xml", default="", help="Optional local RSS XML fixture for offline testing")
    p_wn.set_defaults(func=cmd_whats_new)

    p_cfn = sub.add_parser("cfn-schema", help="Inspect cfn-lint CloudFormation resource schemas locally")
    p_cfn.add_argument("resource_type", nargs="?", default="", help="e.g. AWS::S3Vectors::Index")
    p_cfn.add_argument("--region", default="us-west-2")
    p_cfn.add_argument("--search", default="", help="Search resource types containing substring")
    p_cfn.add_argument("--full", action="store_true", help="Print full JSON schema")
    p_cfn.set_defaults(func=cmd_cfn_schema)

    p_pf = sub.add_parser("pricing-fetch", help="Query public AWS Bulk Price List offer index (no credentials)")
    p_pf.add_argument("--service", default="", help="Substring filter (e.g. Bedrock, S3, DSQL)")
    p_pf.add_argument("--limit", type=int, default=25)
    p_pf.set_defaults(func=cmd_pricing_fetch)

    p_la = sub.add_parser("lab-audit", help="Audit all labs for schema, manifest, frugality, and hygiene")
    p_la.add_argument("--labs-dir", default=str(LABS_DIR))
    p_la.add_argument("--strict", action="store_true")
    p_la.set_defaults(func=cmd_lab_audit)

    p_pa = sub.add_parser("pricing-audit", help="Audit price cards across all labs")
    p_pa.add_argument("--labs-dir", default=str(LABS_DIR))
    p_pa.set_defaults(func=cmd_pricing_audit)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
