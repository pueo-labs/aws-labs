"""Digest-bound claim freshness evaluator (addresses #12)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .lifecycle import template_digest


def evaluate_claim_freshness(lab_root: Path) -> dict[str, Any]:
    """Compare current template sha256 against committed redacted receipts.

    If a lab claims live_verified in manifest.json, its template digest MUST match
    the newest passing live receipt; otherwise the effective evidence tier flips to stale.
    """
    manifest = json.loads((lab_root / "manifest.json").read_text(encoding="utf-8"))
    tpl_path = lab_root / "infra" / "template.yaml"
    current_digest = template_digest(tpl_path) if tpl_path.exists() else ""

    receipts_dir = lab_root / "receipts"
    receipts: list[dict[str, Any]] = []
    if receipts_dir.exists():
        for p in sorted(receipts_dir.glob("*.json"), reverse=True):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                data["_file"] = p.name
                receipts.append(data)
            except json.JSONDecodeError:
                continue

    matching_live = next(
        (
            r
            for r in receipts
            if r.get("mode") == "live"
            and r.get("template_digest_sha256") == current_digest
            and (r.get("summary") or {}).get("passed") is True
            and (r.get("destroy") or {}).get("clean") is True
        ),
        None,
    )

    declared_tier = manifest.get("evidence_tier", "offline_validated")
    if matching_live is not None:
        effective_tier = "live_verified"
        fresh = True
        reason = f"Digest matched passing live receipt {matching_live['_file']}."
    elif declared_tier == "live_verified":
        # Template evolved since live run or no digest-bound live receipt matches current bytes.
        effective_tier = "stale"
        fresh = False
        reason = (
            f"Current template sha256 {current_digest[:12]} has no matching live+clean receipt "
            f"(last live verified: {manifest.get('live_verified_date', 'unknown')})."
        )
    else:
        effective_tier = declared_tier
        fresh = True
        reason = f"Lab is at {declared_tier} tier (offline checks only; no live AWS claim)."

    return {
        "slug": manifest.get("slug", lab_root.name),
        "declared_tier": declared_tier,
        "effective_tier": effective_tier,
        "fresh": fresh,
        "current_template_digest_sha256": current_digest,
        "matching_receipt": matching_live["_file"] if matching_live else None,
        "last_live_verified_date": manifest.get("live_verified_date"),
        "reason": reason,
    }
