#!/usr/bin/env python3
"""Unified zero-AWS-spend control plane CLI across all labs in pueo-labs/aws-labs."""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
LABS_DIR = REPO_ROOT / "labs"
CATALOG_DIR = REPO_ROOT / "catalog"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.aws_labs_core.lifecycle import load_manifest, template_digest
from shared.aws_labs_core.render_claims import evaluate_claim_freshness


def _lab_dirs() -> list[Path]:
    return sorted(p for p in LABS_DIR.iterdir() if p.is_dir() and not p.name.startswith("."))


def cmd_list(_args: argparse.Namespace) -> int:
    rows: list[dict[str, Any]] = []
    for d in _lab_dirs():
        m = load_manifest(d)
        tpl = d / "infra" / "template.yaml"
        fresh = evaluate_claim_freshness(d)
        rows.append(
            {
                "slug": m["slug"],
                "version": m.get("version"),
                "industry": m.get("industry") or m.get("scenario"),
                "declared_tier": m.get("evidence_tier"),
                "effective_tier": fresh["effective_tier"],
                "template_sha256_short": template_digest(tpl)[:12] if tpl.exists() else "",
                "price_date": m.get("price_snapshot_date"),
            }
        )
    print(json.dumps({"count": len(rows), "labs": rows}, indent=2))
    return 0


def cmd_validate_all(args: argparse.Namespace) -> int:
    results = []
    all_ok = True
    for d in _lab_dirs():
        script = d / "scripts" / "validate.py"
        proc = subprocess.run(
            [sys.executable, str(script), "--run-id", args.run_id, "--offline"],
            capture_output=True,
            text=True,
            check=False,
        )
        ok = proc.returncode == 0
        summary = {}
        if ok and proc.stdout.strip().startswith("{"):
            summary = json.loads(proc.stdout).get("summary", {})
        if not ok or not summary.get("passed", False):
            all_ok = False
        results.append(
            {
                "slug": d.name,
                "passed": ok and bool(summary.get("passed", False)),
                "check_count": summary.get("check_count", 0),
                "error": "" if ok else (proc.stderr or proc.stdout).strip()[:200],
            }
        )
    print(json.dumps({"run_id": args.run_id, "mode": "offline", "all_passed": all_ok, "labs": results}, indent=2))
    return 0 if all_ok else 1


def cmd_serve_catalog(args: argparse.Namespace) -> int:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(REPO_ROOT))
    server = http.server.ThreadingHTTPServer((args.host, args.port), handler)
    url = f"http://{args.host}:{args.port}/catalog/workbench.html"
    print(f"Serving aws-labs catalog offline at {url} (Ctrl-C to stop; $0 AWS spend)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Unified control-plane CLI for all aws-labs prototypes")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="List all labs with versions, tiers, and template digests")
    p_list.set_defaults(func=cmd_list)

    p_val = sub.add_parser("validate-all", help="Run --offline validation across every lab")
    p_val.add_argument("--run-id", default="AllOffline01")
    p_val.set_defaults(func=cmd_validate_all)

    p_srv = sub.add_parser("serve-catalog", help="Serve the interactive 12-lab offline workbench locally")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8787)
    p_srv.set_defaults(func=cmd_serve_catalog)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
