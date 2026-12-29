#!/usr/bin/env python3
"""Offline post-quantum (PQ) transport, credential, and managed-service trust inventory verifier.

Implements Issue #34 planning and offline verification with $0.00 AWS spend and zero
new cryptographic dependencies:
- Validates policies/pq_trust_inventory.json across all 23 labs plus reusable modules,
  local studio, and release/artifact signing boundaries.
- Keeps RFC 10024 TLS key-exchange negotiation strictly separate from peer X.509/SigV4/JWT
  authentication, storage/KMS encryption at rest, ephemeral synthetic fixtures, and
  confidential workload reference boundaries.
- Evaluates offline policy/receipt fixtures into deterministic outcomes:
  known_compliant | unsupported | downgraded | unknown (never inferring PQ protection
  from HTTPS-only policies, SSE-S3/KMS settings, provider marketing, or green offline CI).
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INVENTORY_PATH = REPO_ROOT / "policies" / "pq_trust_inventory.json"
DEFAULT_DOC_PATH = REPO_ROOT / "docs" / "PQ_TRUST_INVENTORY.md"
LABS_DIR = REPO_ROOT / "labs"
MODULES_DIR = REPO_ROOT / "modules"

CAPABILITY_STATES = frozenset({"required", "preferred", "unsupported", "unknown"})
AUTH_POSTURES = frozenset({"classical", "hybrid", "pq", "non_cryptographic_policy"})
EVIDENCE_TIERS = frozenset({"design_only", "offline_validated", "observed_live"})
TRAFFIC_SCOPES = frozenset(
    {
        "ephemeral_synthetic_fixture",
        "confidential_workload_reference",
        "release_and_artifact_signing",
    }
)
KMS_OWNERSHIP_STATES = frozenset({"aws_owned", "aws_managed", "customer_managed", "not_applicable"})
RECEIPT_OUTCOMES = frozenset({"known_compliant", "unsupported", "downgraded", "unknown"})
TLS13_MINIMUM_POSTURES = frozenset(
    {
        "enforced_tls13_only",
        "tls12_floor_aws_managed",
        "tls12_floor_aws_and_external_managed",
        "tls12_floor_external_managed",
        "not_applicable_loopback",
    }
)

COMMERCIAL_RFC10024_HYBRID_GROUPS = frozenset(
    {
        "X25519MLKEM768",
        "SecP256r1MLKEM768",
    }
)
CNSA2_HYBRID_GROUPS = frozenset(
    {
        "SecP384r1MLKEM1024",
    }
)
RFC10024_HYBRID_GROUPS = COMMERCIAL_RFC10024_HYBRID_GROUPS | CNSA2_HYBRID_GROUPS
KEX_PROFILE_TIERS = frozenset(
    {
        "commercial_rfc10024",
        "cnsa2_hybrid",
        "classical",
        "unknown",
    }
)
LEGACY_TLS_VERSIONS = frozenset(
    {
        "TLSv1.2",
        "TLSv1.1",
        "TLSv1.0",
        "TLSv1",
        "SSLv3",
    }
)
CLASSICAL_TLS_GROUPS = frozenset(
    {
        "X25519",
        "secp256r1",
        "secp384r1",
        "secp521r1",
        "P-256",
        "P-384",
        "ffdhe2048",
        "ffdhe3072",
    }
)
TLS13_TEMPLATE_PIN_MARKERS = (
    "s3:TlsVersion",
    "TLS_1_3",
    "TLS13",
    "TLSv1.3",
)

# Maps CloudFormation resource types present in a lab template to required service tokens
# that must appear in at least one inventoried hop for that lab.
TEMPLATE_SERVICE_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "AWS::Cognito::UserPool": ("Cognito",),
    "AWS::ApiGatewayV2::Authorizer": ("API Gateway",),
    "AWS::S3::Bucket": ("S3",),
    "AWS::S3Vectors::VectorBucket": ("S3 Vectors",),
    "AWS::S3Tables::TableBucket": ("S3 Tables",),
    "AWS::DSQL::Cluster": ("DSQL",),
    "AWS::Kinesis::Stream": ("Kinesis",),
    "AWS::DynamoDB::Table": ("DynamoDB",),
    "AWS::Athena::WorkGroup": ("Athena",),
    "AWS::CleanRooms::Collaboration": ("Clean Rooms",),
    "AWS::DataZone::Domain": ("DataZone",),
    "AWS::EntityResolution::SchemaMapping": ("Entity Resolution",),
    "AWS::Bedrock::KnowledgeBase": ("Bedrock",),
    "AWS::Bedrock::Guardrail": ("Bedrock",),
    "AWS::Bedrock::IntelligentPromptRouter": ("Bedrock",),
    "AWS::Bedrock::DataAutomationProject": ("Bedrock",),
    "AWS::BedrockAgentCore::Gateway": ("AgentCore",),
    "AWS::BedrockAgentCore::Runtime": ("AgentCore",),
    "AWS::BedrockAgentCore::BrowserCustom": ("BrowserCustom",),
    "AWS::BedrockAgentCore::CodeInterpreterCustom": ("CodeInterpreterCustom",),
    "AWS::BedrockAgentCore::OAuth2CredentialProvider": ("OAuth2",),
}

REQUIRED_TOP_KEYS = (
    "schema_version",
    "issue_ref",
    "baseline_commit",
    "reviewed_date",
    "standards_references",
    "standards_milestones",
    "live_pilot_policy",
    "re_evaluation_triggers",
    "hops",
)


def load_inventory(path: Path = DEFAULT_INVENTORY_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _extract_cfn_resource_types(template_path: Path) -> set[str]:
    raw = template_path.read_text(encoding="utf-8")
    return set(re.findall(r"^\s+Type:\s*(AWS::[A-Za-z0-9]+::[A-Za-z0-9]+)", raw, flags=re.MULTILINE))


def _template_pins_tls13(template_path: Path) -> bool:
    non_comment_lines = [
        line
        for line in template_path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    ]
    body = "\n".join(non_comment_lines)
    return any(marker in body for marker in TLS13_TEMPLATE_PIN_MARKERS)


def validate_standards_milestones(milestones: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(milestones, dict):
        return ["standards_milestones must be an object"]

    cnsa = milestones.get("cnsa_2_0")
    if not isinstance(cnsa, dict):
        errors.append("standards_milestones.cnsa_2_0 must be an object")
    else:
        expected_cnsa = {
            "acquisition_gate": "2027-01-01",
            "legacy_retirement": "2030-12-31",
            "operational_mandate": "2031-12-31",
            "tls_minimum_version": "TLSv1.3",
        }
        for key, expected in expected_cnsa.items():
            if cnsa.get(key) != expected:
                errors.append(
                    f"standards_milestones.cnsa_2_0.{key} must be '{expected}' (got {cnsa.get(key)!r})"
                )
        for text_key in ("authority", "scope_note"):
            if not cnsa.get(text_key):
                errors.append(f"standards_milestones.cnsa_2_0 missing '{text_key}'")
        primitives = cnsa.get("target_primitives")
        if not isinstance(primitives, dict):
            errors.append("standards_milestones.cnsa_2_0.target_primitives must be an object")
        else:
            required_primitive_tokens = {
                "key_establishment": ("ML-KEM-1024", "SecP384r1MLKEM1024"),
                "digital_signatures": ("ML-DSA-87",),
                "stateful_hash_signatures": ("LMS", "XMSS"),
                "symmetric_encryption": ("AES-256",),
                "hashing": ("SHA-384", "SHA-512"),
            }
            for category, tokens in required_primitive_tokens.items():
                values = primitives.get(category)
                if not isinstance(values, list) or not values:
                    errors.append(
                        f"standards_milestones.cnsa_2_0.target_primitives.{category} must be a non-empty list"
                    )
                    continue
                joined = " ".join(str(v) for v in values)
                for tok in tokens:
                    if tok not in joined:
                        errors.append(
                            f"standards_milestones.cnsa_2_0.target_primitives.{category} missing '{tok}'"
                        )

    nist = milestones.get("nist_ir_8547")
    if not isinstance(nist, dict):
        errors.append("standards_milestones.nist_ir_8547 must be an object")
    else:
        expected_nist = {
            "published_month": "2026-10",
            "classical_pkc_deprecated_after": "2030-12-31",
            "classical_pkc_disallowed_after": "2035-12-31",
        }
        for key, expected in expected_nist.items():
            if nist.get(key) != expected:
                errors.append(
                    f"standards_milestones.nist_ir_8547.{key} must be '{expected}' (got {nist.get(key)!r})"
                )
        for text_key in ("authority", "scope_note"):
            if not nist.get(text_key):
                errors.append(f"standards_milestones.nist_ir_8547 missing '{text_key}'")

    tiers = milestones.get("tls_kex_profile_tiers")
    if not isinstance(tiers, dict):
        errors.append("standards_milestones.tls_kex_profile_tiers must be an object")
    else:
        commercial = tiers.get("commercial_rfc10024")
        if not isinstance(commercial, dict):
            errors.append("standards_milestones.tls_kex_profile_tiers.commercial_rfc10024 must be an object")
        else:
            if "X25519MLKEM768" not in (commercial.get("groups") or []):
                errors.append("commercial_rfc10024 tier must include 'X25519MLKEM768'")
            codepoints = commercial.get("codepoints") or {}
            if codepoints.get("X25519MLKEM768") != "0x11EC":
                errors.append("commercial_rfc10024 tier must map X25519MLKEM768 to '0x11EC'")
            if not commercial.get("non_claim"):
                errors.append("commercial_rfc10024 tier missing 'non_claim'")

        cnsa_tier = tiers.get("cnsa2_hybrid")
        if not isinstance(cnsa_tier, dict):
            errors.append("standards_milestones.tls_kex_profile_tiers.cnsa2_hybrid must be an object")
        else:
            if "SecP384r1MLKEM1024" not in (cnsa_tier.get("groups") or []):
                errors.append("cnsa2_hybrid tier must include 'SecP384r1MLKEM1024'")
            codepoints = cnsa_tier.get("codepoints") or {}
            if codepoints.get("SecP384r1MLKEM1024") != "0x11ED":
                errors.append("cnsa2_hybrid tier must map SecP384r1MLKEM1024 to '0x11ED'")
            if not cnsa_tier.get("non_claim"):
                errors.append("cnsa2_hybrid tier missing 'non_claim'")

    return errors


def validate_hop_entry(hop: dict[str, Any], index: int) -> list[str]:
    errors: list[str] = []
    prefix = f"hops[{index}] ({hop.get('hop_id', 'missing_id')})"

    for field in (
        "hop_id",
        "scope_id",
        "scope_kind",
        "caller",
        "service",
        "traffic_scope",
        "data_classification",
        "data_lifetime",
        "transport_provider",
        "region",
        "reviewed_date",
        "tls_1_3_minimum",
        "tls_kex_rfc10024",
        "peer_auth_and_signatures",
        "storage_kms_backup",
        "managed_service_boundary",
    ):
        if field not in hop or hop[field] in (None, ""):
            errors.append(f"{prefix}: missing required field '{field}'")

    if hop.get("traffic_scope") not in TRAFFIC_SCOPES:
        errors.append(f"{prefix}: invalid traffic_scope '{hop.get('traffic_scope')}'")

    tls13 = hop.get("tls_1_3_minimum")
    if not isinstance(tls13, dict):
        errors.append(f"{prefix}: tls_1_3_minimum must be an object")
    else:
        posture = tls13.get("posture")
        pins_tls13 = tls13.get("template_pins_tls13")
        rationale = tls13.get("rationale")
        if posture not in TLS13_MINIMUM_POSTURES:
            errors.append(f"{prefix}: invalid tls_1_3_minimum.posture '{posture}'")
        if not isinstance(pins_tls13, bool):
            errors.append(f"{prefix}: tls_1_3_minimum.template_pins_tls13 must be a boolean")
        if not rationale:
            errors.append(f"{prefix}: missing tls_1_3_minimum.rationale")
        is_local_loopback = hop.get("scope_kind") == "local" and hop.get("region") == "local-offline"
        if posture == "not_applicable_loopback" and not is_local_loopback:
            errors.append(
                f"{prefix}: false assurance blocked - non-local network hop cannot use "
                "tls_1_3_minimum.posture='not_applicable_loopback'"
            )
        if is_local_loopback and posture != "not_applicable_loopback":
            errors.append(
                f"{prefix}: local-offline loopback hop must use "
                "tls_1_3_minimum.posture='not_applicable_loopback'"
            )
        if posture == "enforced_tls13_only" and pins_tls13 is not True:
            errors.append(
                f"{prefix}: tls_1_3_minimum.posture='enforced_tls13_only' requires template_pins_tls13=true"
            )
        if posture != "enforced_tls13_only" and pins_tls13 is True:
            errors.append(
                f"{prefix}: tls_1_3_minimum.template_pins_tls13=true requires posture='enforced_tls13_only'"
            )

    kex = hop.get("tls_kex_rfc10024")
    if not isinstance(kex, dict):
        errors.append(f"{prefix}: tls_kex_rfc10024 must be an object")
    else:
        cap = kex.get("capability")
        tier = kex.get("evidence_tier")
        group = kex.get("negotiated_group")
        if cap not in CAPABILITY_STATES:
            errors.append(f"{prefix}: invalid tls_kex_rfc10024.capability '{cap}'")
        if tier not in EVIDENCE_TIERS:
            errors.append(f"{prefix}: invalid tls_kex_rfc10024.evidence_tier '{tier}'")
        if not kex.get("policy_floor"):
            errors.append(f"{prefix}: missing tls_kex_rfc10024.policy_floor")
        if tier != "observed_live" and group != "unknown":
            errors.append(
                f"{prefix}: false assurance blocked - non-live evidence_tier '{tier}' "
                f"must keep negotiated_group='unknown' (got '{group}')"
            )
        if tier == "observed_live" and not kex.get("observed_evidence_ref"):
            errors.append(f"{prefix}: observed_live hop missing observed_evidence_ref")

    auth = hop.get("peer_auth_and_signatures")
    if not isinstance(auth, dict):
        errors.append(f"{prefix}: peer_auth_and_signatures must be an object")
    else:
        if auth.get("cryptographic_posture") not in AUTH_POSTURES:
            errors.append(f"{prefix}: invalid peer_auth_and_signatures.cryptographic_posture")
        if auth.get("capability") not in CAPABILITY_STATES:
            errors.append(f"{prefix}: invalid peer_auth_and_signatures.capability")
        for sub in ("mechanism", "service_controls"):
            if not auth.get(sub):
                errors.append(f"{prefix}: missing peer_auth_and_signatures.{sub}")

    storage = hop.get("storage_kms_backup")
    if not isinstance(storage, dict):
        errors.append(f"{prefix}: storage_kms_backup must be an object")
    else:
        if storage.get("kms_key_ownership") not in KMS_OWNERSHIP_STATES:
            errors.append(f"{prefix}: invalid storage_kms_backup.kms_key_ownership")
        for sub in ("encryption_at_rest", "key_rotation", "backup_policy"):
            if not storage.get(sub):
                errors.append(f"{prefix}: missing storage_kms_backup.{sub}")

    return errors


def audit_inventory(
    inventory_path: Path = DEFAULT_INVENTORY_PATH,
    labs_dir: Path = LABS_DIR,
) -> dict[str, Any]:
    raw_text = inventory_path.read_text(encoding="utf-8")
    findings: list[str] = []

    if "\u2014" in raw_text or "\u2013" in raw_text:
        findings.append("Inventory file contains forbidden em-dash or en-dash characters")

    data = json.loads(raw_text)
    for key in REQUIRED_TOP_KEYS:
        if key not in data:
            findings.append(f"Missing required top-level key '{key}'")

    findings.extend(validate_standards_milestones(data.get("standards_milestones")))

    pilot = data.get("live_pilot_policy") or {}
    if pilot.get("executed") is not False:
        findings.append("live_pilot_policy.executed must be false for planning inventory")
    if pilot.get("authorized") is not False:
        findings.append("live_pilot_policy.authorized must be false until explicit operator sign-off")

    hops = data.get("hops") or []
    seen_hop_ids: set[str] = set()
    hops_by_scope: dict[str, list[dict[str, Any]]] = {}

    for idx, hop in enumerate(hops):
        findings.extend(validate_hop_entry(hop, idx))
        hid = str(hop.get("hop_id", ""))
        if hid in seen_hop_ids:
            findings.append(f"Duplicate hop_id '{hid}'")
        seen_hop_ids.add(hid)
        hops_by_scope.setdefault(str(hop.get("scope_id", "")), []).append(hop)

    actual_labs = sorted(p.name for p in labs_dir.iterdir() if p.is_dir() and not p.name.startswith("."))
    inventoried_labs = sorted(
        {str(h["scope_id"]) for h in hops if h.get("scope_kind") == "lab"}
    )

    missing_labs = sorted(set(actual_labs) - set(inventoried_labs))
    orphan_labs = sorted(set(inventoried_labs) - set(actual_labs))
    if missing_labs:
        findings.append(f"Missing labs from PQ inventory: {missing_labs}")
    if orphan_labs:
        findings.append(f"Orphan lab slugs in PQ inventory: {orphan_labs}")

    # Verify non-lab trust boundaries are explicitly recorded and kept distinct
    for required_scope in (
        "module:frugal-serverless-web-bff",
        "local:architecture-studio",
        "release:artifact-signing",
    ):
        if required_scope not in hops_by_scope:
            findings.append(f"Missing required boundary scope '{required_scope}'")

    # Verify all three traffic scopes are explicitly represented
    represented_scopes = {h.get("traffic_scope") for h in hops}
    missing_traffic_scopes = sorted(TRAFFIC_SCOPES - represented_scopes)
    if missing_traffic_scopes:
        findings.append(f"Missing traffic_scope separation categories: {missing_traffic_scopes}")

    # Cross-check every lab's CloudFormation template against its recorded hops
    for lab_slug in actual_labs:
        tpl_path = labs_dir / lab_slug / "infra" / "template.yaml"
        if not tpl_path.is_file():
            findings.append(f"Lab '{lab_slug}' missing infra/template.yaml")
            continue
        cfn_types = _extract_cfn_resource_types(tpl_path)
        pins_tls13_in_tpl = _template_pins_tls13(tpl_path)
        lab_hops = hops_by_scope.get(lab_slug, [])
        for hop in lab_hops:
            tls13 = hop.get("tls_1_3_minimum") or {}
            if (tls13.get("posture") == "enforced_tls13_only" or tls13.get("template_pins_tls13") is True) and not pins_tls13_in_tpl:
                findings.append(
                    f"Lab '{lab_slug}' hop '{hop.get('hop_id')}' false assurance blocked - "
                    "claims TLS 1.3-only pinning but infra/template.yaml does not pin TLS 1.3"
                )
        combined_text = " ".join(
            f"{h.get('service', '')} {h.get('caller', '')} "
            f"{(h.get('peer_auth_and_signatures') or {}).get('mechanism', '')} "
            f"{(h.get('storage_kms_backup') or {}).get('encryption_at_rest', '')}"
            for h in lab_hops
        ).lower()
        for cfn_type, required_tokens in TEMPLATE_SERVICE_REQUIREMENTS.items():
            if cfn_type in cfn_types:
                if not any(tok.lower() in combined_text for tok in required_tokens):
                    findings.append(
                        f"Lab '{lab_slug}' declares {cfn_type} in template.yaml "
                        f"but no inventoried hop covers {required_tokens}"
                    )

    tls13_posture_counts: dict[str, int] = {}
    for hop in hops:
        posture = str((hop.get("tls_1_3_minimum") or {}).get("posture", "missing"))
        tls13_posture_counts[posture] = tls13_posture_counts.get(posture, 0) + 1

    resolved_inv = inventory_path.resolve()
    display_path = (
        resolved_inv.relative_to(REPO_ROOT).as_posix()
        if resolved_inv.is_relative_to(REPO_ROOT)
        else str(inventory_path)
    )
    return {
        "auditor": "pq-trust-inventory",
        "inventory_path": display_path,
        "labs_total": len(actual_labs),
        "labs_inventoried": len(inventoried_labs),
        "total_hops": len(hops),
        "tls13_minimum_postures": dict(sorted(tls13_posture_counts.items())),
        "live_pilot_executed": bool(pilot.get("executed", False)),
        "finding_count": len(findings),
        "passed": len(findings) == 0,
        "findings": findings,
    }


def evaluate_pq_receipt(receipt: dict[str, Any]) -> dict[str, Any]:
    """Classify an offline or observed PQ transport/auth receipt without false assurance.

    Strictly separates:
    - tls_kex (TLS 1.3 minimum enforcement + RFC 10024 / CNSA 2.0 hybrid ML-KEM KEX tier)
    - peer_auth (server X.509 cert / IAM SigV4 / Cognito JWT / OAuth2 signatures)
    - storage_at_rest (S3 SSE / KMS / DynamoDB encryption at rest)

    Never infers PQ key exchange, FIPS validation, or PQ authentication from HTTPS-only
    policies, SSE-S3/KMS settings, provider marketing, or passing offline CI checks.
    Any receipt reporting TLS 1.2 or lower (or missing TLS version) never classifies as
    known_compliant.
    """
    policy_cap = str(receipt.get("policy_tls_kex_capability", "unknown"))
    if policy_cap not in CAPABILITY_STATES:
        policy_cap = "unknown"

    evidence_tier = str(receipt.get("evidence_tier", "offline_validated"))
    observed = receipt.get("tls_observation") or {}
    negotiated_group = observed.get("negotiated_group")
    tls_version = observed.get("tls_version")
    probe_error = observed.get("probe_error")
    downgrade_flag = bool(observed.get("downgrade_detected", False))
    expected_groups = set(observed.get("expected_pq_groups") or [])
    client_offered = set(observed.get("client_offered_groups") or [])
    server_prior_pq = bool(observed.get("server_previously_observed_pq", False))
    server_pq_supported = observed.get("server_pq_supported")
    static_signals = receipt.get("static_controls") or {}

    warnings: list[str] = []
    pq_kex_established = False
    tls13_minimum_met = False
    kex_profile_tier = "unknown"

    if evidence_tier != "observed_live" or probe_error:
        tls_kex_outcome = "unknown"
        policy_satisfied = False
        if (
            static_signals.get("https_only")
            or static_signals.get("sse_enabled")
            or static_signals.get("offline_ci_green")
        ):
            warnings.append(
                "Static HTTPS, SSE, or green offline CI checks do not establish TLS 1.3 "
                "minimum enforcement, RFC 10024 TLS key-exchange negotiation, or "
                "post-quantum authentication."
            )
        if probe_error:
            warnings.append(f"Handshake observation unavailable due to probe error: {probe_error}")
    elif not tls_version or str(tls_version).lower() == "unknown":
        tls_kex_outcome = "unknown"
        policy_satisfied = False
        warnings.append(
            "Observed handshake is missing tls_version; TLS 1.3 minimum cannot be verified "
            "and receipt cannot classify as known_compliant."
        )
    elif str(tls_version) in LEGACY_TLS_VERSIONS:
        tls13_minimum_met = False
        policy_satisfied = False
        if negotiated_group in CLASSICAL_TLS_GROUPS:
            kex_profile_tier = "classical"
        else:
            kex_profile_tier = "unknown"
        is_tls12_downgrade = (
            downgrade_flag
            or policy_cap == "required"
            or server_prior_pq
            or (
                bool(expected_groups & RFC10024_HYBRID_GROUPS)
                and bool(client_offered & RFC10024_HYBRID_GROUPS)
                and server_pq_supported is not False
            )
        )
        if is_tls12_downgrade:
            tls_kex_outcome = "downgraded"
            warnings.append(
                f"TLS 1.3 minimum violated: legacy '{tls_version}' (group '{negotiated_group}') "
                "negotiated despite required or hybrid PQ TLS 1.3 policy."
            )
        else:
            tls_kex_outcome = "unsupported"
            warnings.append(
                f"TLS 1.3 minimum violated: legacy '{tls_version}' (group '{negotiated_group}') "
                "does not satisfy the TLS 1.3 floor or support RFC 10024 hybrid PQ KEX."
            )
        if negotiated_group in RFC10024_HYBRID_GROUPS:
            warnings.append(
                f"Invalid handshake telemetry: RFC 10024 hybrid group '{negotiated_group}' "
                f"requires TLSv1.3 and cannot be accepted on '{tls_version}'."
            )
    elif str(tls_version) != "TLSv1.3":
        tls_kex_outcome = "unknown"
        policy_satisfied = False
        warnings.append(
            f"Unrecognized TLS version {tls_version!r}; TLS 1.3 minimum cannot be verified."
        )
    else:
        tls13_minimum_met = True
        if not negotiated_group or str(negotiated_group).lower() == "unknown":
            tls_kex_outcome = "unknown"
            policy_satisfied = False
            warnings.append(
                "TLSv1.3 negotiated but key-exchange group is missing or unknown; "
                "receipt cannot classify as known_compliant."
            )
        elif negotiated_group in RFC10024_HYBRID_GROUPS:
            tls_kex_outcome = "known_compliant"
            pq_kex_established = True
            policy_satisfied = policy_cap in ("required", "preferred", "unknown")
            if negotiated_group in CNSA2_HYBRID_GROUPS:
                kex_profile_tier = "cnsa2_hybrid"
                warnings.append(
                    "SecP384r1MLKEM1024 aligns with CNSA 2.0 ML-KEM-1024 hybrid key-exchange "
                    "parameters for confidentiality only; it does not establish FIPS 140-3 "
                    "validation or post-quantum peer authentication."
                )
            else:
                kex_profile_tier = "commercial_rfc10024"
        elif negotiated_group in CLASSICAL_TLS_GROUPS:
            kex_profile_tier = "classical"
            is_downgrade = (
                downgrade_flag
                or policy_cap == "required"
                or (
                    bool(expected_groups & RFC10024_HYBRID_GROUPS)
                    and bool(client_offered & RFC10024_HYBRID_GROUPS)
                    and server_prior_pq
                )
            )
            if is_downgrade:
                tls_kex_outcome = "downgraded"
                policy_satisfied = False
                warnings.append(
                    f"Classical group '{negotiated_group}' negotiated despite required or previously "
                    "observed RFC 10024 hybrid ML-KEM support."
                )
            elif server_pq_supported is False or policy_cap in ("preferred", "unsupported"):
                tls_kex_outcome = "unsupported"
                policy_satisfied = policy_cap == "unsupported"
                warnings.append(
                    f"Peer negotiated classical group '{negotiated_group}'; RFC 10024 hybrid PQ KEX "
                    "is unsupported on this observed client/endpoint path."
                )
            else:
                tls_kex_outcome = "unsupported"
                policy_satisfied = False
        else:
            tls_kex_outcome = "unknown"
            policy_satisfied = False
            warnings.append(f"Unrecognized negotiated group or TLS version: {negotiated_group!r} / {tls_version!r}")

    peer_auth = receipt.get("peer_auth") or {}
    auth_posture = str(peer_auth.get("cryptographic_posture", "unknown"))
    if auth_posture not in AUTH_POSTURES:
        auth_posture = "unknown"
    pq_auth_established = auth_posture == "pq"
    hybrid_auth_established = auth_posture == "hybrid"

    if pq_kex_established and not (pq_auth_established or hybrid_auth_established):
        warnings.append(
            "RFC 10024 hybrid TLS key exchange protects confidentiality against future quantum "
            "decryption only; peer certificate, SigV4, or JWT authentication remains classical."
        )

    storage = receipt.get("storage_at_rest") or {}

    return {
        "receipt_id": receipt.get("receipt_id", "unnamed"),
        "hop_id": receipt.get("hop_id", "unknown"),
        "evidence_tier": evidence_tier,
        "policy_tls_kex_capability": policy_cap,
        "tls_kex": {
            "outcome": tls_kex_outcome,
            "negotiated_group": negotiated_group if (evidence_tier == "observed_live" and negotiated_group) else "unknown",
            "tls_version": tls_version if (evidence_tier == "observed_live" and tls_version) else "unknown",
            "tls13_minimum_met": tls13_minimum_met,
            "kex_profile_tier": kex_profile_tier,
            "pq_kex_established": pq_kex_established,
            "policy_satisfied": policy_satisfied,
        },
        "peer_auth": {
            "mechanism": peer_auth.get("mechanism", "unknown"),
            "cryptographic_posture": auth_posture,
            "pq_auth_established": pq_auth_established,
            "hybrid_auth_established": hybrid_auth_established,
        },
        "storage_at_rest": {
            "encryption_at_rest": storage.get("encryption_at_rest", "unknown"),
            "kms_key_ownership": storage.get("kms_key_ownership", "unknown"),
            "proves_pq_transport": False,
        },
        "end_to_end_pq_established": pq_kex_established and (pq_auth_established or hybrid_auth_established),
        "warnings": warnings,
    }


def render_markdown(inventory: dict[str, Any]) -> str:
    hops: list[dict[str, Any]] = inventory["hops"]
    pilot = inventory["live_pilot_policy"]
    milestones = inventory["standards_milestones"]
    cnsa = milestones["cnsa_2_0"]
    nist = milestones["nist_ir_8547"]
    tiers = milestones["tls_kex_profile_tiers"]
    lab_hops = [h for h in hops if h["scope_kind"] == "lab"]
    boundary_hops = [h for h in hops if h["scope_kind"] != "lab"]
    lab_count = len({h["scope_id"] for h in lab_hops})

    lines = [
        "# Post-Quantum Transport, Credential, and Managed-Service Trust Inventory",
        "",
        f"**Reviewed Date:** `{inventory['reviewed_date']}` | "
        f"**Schema:** `v{inventory['schema_version']}` | "
        f"**Baseline Commit:** `{inventory['baseline_commit']}` | "
        f"**Coverage:** All {lab_count} labs + reusable BFF module + local studio + release/artifact signing ({len(hops)} hops) | "
        "**Live AWS Spend:** `$0.00` (planning and offline validation only)",
        "",
        "## 1. Purpose and Non-Claims",
        "",
        "This inventory prepares `pueo-labs/aws-labs` for the post-quantum cryptography (PQC) transition using risk-first inventory and cryptographic agility principles aligned with:",
        "",
    ]
    for ref in inventory["standards_references"]:
        lines.append(f"- [{ref['title']}]({ref['url']}): {ref['note']}")

    lines.extend(
        [
            "",
            "**Explicit non-claims (zero false assurance):**",
            "",
            "- Checking `aws:SecureTransport: true` (HTTPS-only S3 bucket policies), SSE-S3/KMS at rest, or passing offline CI (`cfn-lint`, `policy_gate.py`, `moto`, `Stubber`) does **not** establish TLS 1.3-only pinning, RFC 10024 hybrid ML-KEM TLS key exchange, post-quantum certificate/JWT authentication, FIPS 140-3 validation, or live AWS endpoint behavior.",
            "- Every hop in this repository-level inventory records `negotiated_group: unknown` until an independently observed live handshake receipt (bound to endpoint, region, date, and client TLS stack) is recorded.",
            "- None of the 23 sandbox CloudFormation templates pin TLS 1.3-only (`s3:TlsVersion >= 1.3` or custom domain TLS 1.3 SecurityPolicy); AWS-managed regional endpoints are recorded honestly as `tls12_floor_aws_managed` (or `tls12_floor_aws_and_external_managed` / `tls12_floor_external_managed` where external endpoints participate).",
            "- No unconditional claim is made that every AWS regional endpoint or managed service either does or does not negotiate hybrid PQ key exchange.",
            "- Ephemeral synthetic fixture traffic (`ephemeral_synthetic_fixture`), reference confidential workload hops if promoted (`confidential_workload_reference`), and release/artifact signing (`release_and_artifact_signing`) are tracked separately.",
            "",
            "## 2. Late-2026 Standards Milestones and KEX Profile Tiers",
            "",
            "| Framework | Key Milestones | Target Primitives / Scope | Non-Claim Boundary |",
            "| --- | --- | --- | --- |",
            f"| **{cnsa['authority']}** | Acquisition gate: `{cnsa['acquisition_gate']}`; Legacy retirement: `{cnsa['legacy_retirement']}`; Operational mandate: `{cnsa['operational_mandate']}` | "
            f"KEX: {', '.join(cnsa['target_primitives']['key_establishment'])}; "
            f"Signatures: {', '.join(cnsa['target_primitives']['digital_signatures'])}; "
            f"Stateful hash sigs: {', '.join(cnsa['target_primitives']['stateful_hash_signatures'])}; "
            f"Symmetric: {', '.join(cnsa['target_primitives']['symmetric_encryption'])}; "
            f"Hash: {', '.join(cnsa['target_primitives']['hashing'])}; "
            f"Transport floor: `{cnsa['tls_minimum_version']}` minimum | {cnsa['scope_note']} |",
            f"| **{nist['authority']}** | Published: `{nist['published_month']}`; Classical PKC deprecated after `{nist['classical_pkc_deprecated_after']}`; Classical PKC disallowed after `{nist['classical_pkc_disallowed_after']}` | "
            "Risk-first transition off quantum-vulnerable RSA/ECDSA/ECDH; separates in-transit key establishment (HNDL confidentiality) from peer authentication and long-lived signatures | "
            f"{nist['scope_note']} |",
            "",
            "### TLS 1.3 Key-Exchange Profile Tiers (`kex_profile_tier`)",
            "",
            "| Tier | TLS 1.3 Groups (IANA Codepoints) | What It Covers | Explicit Non-Claim |",
            "| --- | --- | --- | --- |",
            f"| `commercial_rfc10024` | `X25519MLKEM768` (`{tiers['commercial_rfc10024']['codepoints']['X25519MLKEM768']}`), `SecP256r1MLKEM768` (`{tiers['commercial_rfc10024']['codepoints']['SecP256r1MLKEM768']}`) | Commercial internet hybrid ML-KEM-768 key exchange under IETF RFC 10024 on TLS 1.3. | {tiers['commercial_rfc10024']['non_claim']} |",
            f"| `cnsa2_hybrid` | `SecP384r1MLKEM1024` (`{tiers['cnsa2_hybrid']['codepoints']['SecP384r1MLKEM1024']}`) | CNSA 2.0 aligned hybrid ML-KEM-1024 + P-384 key exchange on TLS 1.3. | {tiers['cnsa2_hybrid']['non_claim']} |",
            "| `classical` | `X25519`, `secp256r1`, `secp384r1`, `secp521r1`, `ffdhe2048/3072` | Classical ECDHE/FFDHE key exchange only; vulnerable to HNDL decryption by a future CRQC. | Fails hybrid PQ policy checks; TLS 1.2 or lower always fails TLS 1.3 minimum enforcement. |",
            "| `unknown` | Unobserved, missing TLS version, probe error, or non-live static checks | No verified live TLS 1.3 handshake group observation. | Never promoted to `known_compliant` from HTTPS-only, SSE-S3, or green offline CI. |",
            "",
            "## 3. Evidence Tier Separation and Provider Constraints",
            "",
            "| Evidence Tier | What It Proves | What It Never Proves | Status Here |",
            "| --- | --- | --- | --- |",
            "| `design_only` | Intended hop topology, AWS managed-service boundary, data classification, and key ownership from architecture specs. | Live TLS version/group negotiation, server certificate algorithms, or runtime AWS behavior. | Recorded for all hops |",
            "| `offline_validated` | CloudFormation template controls (`aws:SecureTransport`, SSE-S3/KMS, Cognito JWT config), TLS 1.3 pinning non-claim audit (`tools/pq_inventory.py audit --strict`), and offline receipt classifier (`known_compliant`, `unsupported`, `downgraded`, `unknown`). | Live negotiated TLS 1.3 version, RFC 10024/CNSA 2.0 KEX group, AWS edge TLS termination settings, or KMS/Cognito signing upgrades. | Verified locally (`$0.00`) |",
            "| `observed_live` | Independently observed TLS 1.3 version, negotiated key-exchange group, peer certificate/JWKS algorithm, date, region, and client library version from an authorized sandbox run. | Permanent behavior across other regions, accounts, or future service updates. | **NOT RUN** (unauthorized) |",
            "",
            "### Separation of Cryptographic Trust Layers",
            "",
            "1. **TLS 1.3 Minimum and Key Exchange (RFC 10024 / CNSA 2.0 Hybrid):** Protects confidentiality of in-transit traffic against harvest-now-decrypt-later (HNDL) threats only when `TLSv1.3` is negotiated with a hybrid ML-KEM group (`commercial_rfc10024` such as `X25519MLKEM768` `0x11EC`, or `cnsa2_hybrid` `SecP384r1MLKEM1024` `0x11ED`). Any receipt reporting TLS 1.2 or lower (or missing `tls_version`) fails the TLS 1.3 floor and never classifies as `known_compliant`. Capability states are strictly `required`, `preferred`, `unsupported`, or `unknown`.",
            "2. **Peer Authentication, Tokens, and Long-Lived Signatures:** Server X.509 WebPKI certificates, IAM SigV4 (HMAC-SHA256 via STS temporary credentials), Amazon Cognito JWTs (`RS256` JWKS), OAuth2 bearer tokens, AgentCore `BrowserSigning` (HTTP Message Signatures), and Git/release artifact signatures remain **classical** or **non-cryptographic policy** (`Cedar`) today. Negotiating hybrid PQ TLS key exchange (`X25519MLKEM768` or `SecP384r1MLKEM1024`) does **not** make peer auth, JWT signing, or release signatures post-quantum (`ML-DSA-87`, `LMS`, `XMSS`).",
            "3. **Storage, KMS, and Backup Encryption at Rest:** S3 SSE-S3 (`AES256`), DynamoDB AES-256, Kinesis AWS-managed KMS (`alias/aws/kinesis`), and service-managed encryption use symmetric AES-256 data encryption with AWS-owned or AWS-managed key wrapping. None of the 23 sandbox labs declare a customer-managed `AWS::KMS::Key` today; sandbox retention defaults to 1-day S3 expiry and <= 7-day CloudWatch Logs retention.",
            "",
            "## 4. Shared Platform, Module, Local Studio, and Release Boundaries",
            "",
            "| Scope | Hop ID | Caller -> Service | Traffic Scope | TLS 1.3 Minimum Posture | TLS KEX (RFC 10024) | Peer Auth / Signatures | Storage / KMS / Rotation | Managed-Service Boundary |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )

    def _row(h: dict[str, Any]) -> str:
        tls13 = h["tls_1_3_minimum"]
        kex = h["tls_kex_rfc10024"]
        auth = h["peer_auth_and_signatures"]
        st = h["storage_kms_backup"]
        return (
            f"| `{h['scope_id']}` | `{h['hop_id']}` | {h['caller']} -> {h['service']} | "
            f"`{h['traffic_scope']}` | `{tls13['posture']}` (pins_tls13=`{str(tls13['template_pins_tls13']).lower()}`) | "
            f"cap=`{kex['capability']}`, group=`{kex['negotiated_group']}`, tier=`{kex['evidence_tier']}` | "
            f"`{auth['cryptographic_posture']}` ({auth['mechanism']}) | "
            f"{st['encryption_at_rest']} / `{st['kms_key_ownership']}` / {st['key_rotation']} | "
            f"{h['managed_service_boundary']} |"
        )

    for h in boundary_hops:
        lines.append(_row(h))

    lines.extend(
        [
            "",
            f"## 5. Per-Hop Inventory Across All {lab_count} Reference Labs",
            "",
            "All lab entries below are reviewed for default region `us-west-2` on "
            f"`{inventory['reviewed_date']}`. Every lab in this repository executes on 100% synthetic "
            "fixtures offline; the `data_classification` and `traffic_scope` fields in "
            "`policies/pq_trust_inventory.json` distinguish ephemeral synthetic sandbox traffic from "
            "confidential workload exposure if a blueprint is later promoted to a regulated pilot.",
            "",
            "| Lab | Hop ID | Caller -> Service | Traffic Scope | TLS 1.3 Minimum Posture | TLS KEX (RFC 10024) | Peer Auth / Signatures | Storage / KMS / Rotation | Managed-Service Boundary |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )

    for h in lab_hops:
        lines.append(_row(h))

    lines.extend(
        [
            "",
            "## 6. Offline Policy and Receipt Verification (`$0.00` Spend)",
            "",
            "Run the machine-checkable inventory audit and offline receipt evaluator locally with zero AWS credentials:",
            "",
            "```bash",
            "python tools/pq_inventory.py audit --strict",
            "python tools/pq_inventory.py evaluate-receipt tests/fixtures/pq_receipts/known_hybrid_kex_classical_auth.json",
            "python tools/pq_inventory.py evaluate-receipt tests/fixtures/pq_receipts/known_cnsa2_hybrid_kex_classical_auth.json",
            "python tools/pq_inventory.py evaluate-receipt tests/fixtures/pq_receipts/unsupported_classical_only.json",
            "python tools/pq_inventory.py evaluate-receipt tests/fixtures/pq_receipts/downgraded_from_hybrid.json",
            "python tools/pq_inventory.py evaluate-receipt tests/fixtures/pq_receipts/downgraded_tls12_legacy.json",
            "python tools/pq_inventory.py evaluate-receipt tests/fixtures/pq_receipts/unknown_static_https_only.json",
            "```",
            "",
            "Offline fixtures in `tests/fixtures/pq_receipts/` verify TLS 1.3 minimum enforcement, KEX profile tiering, and zero false assurance:",
            "",
            "| Fixture | Expected `tls_kex.outcome` | `tls13_minimum_met` | `kex_profile_tier` | `pq_kex_established` | `peer_auth.cryptographic_posture` | `end_to_end_pq_established` | Key Guardrail Verified |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
            "| `known_hybrid_kex_classical_auth.json` | `known_compliant` | `true` | `commercial_rfc10024` | `true` | `classical` | `false` | Commercial RFC 10024 `X25519MLKEM768` (`0x11EC`) KEX does NOT falsely imply PQ peer auth or CNSA 2.0 Level 5. |",
            "| `known_cnsa2_hybrid_kex_classical_auth.json` | `known_compliant` | `true` | `cnsa2_hybrid` | `true` | `classical` | `false` | CNSA 2.0 hybrid `SecP384r1MLKEM1024` (`0x11ED`) surfaces `cnsa2_hybrid` tier without claiming FIPS validation or PQ peer auth. |",
            "| `unsupported_classical_only.json` | `unsupported` | `true` | `classical` | `false` | `classical` | `false` | Classical-only TLS 1.3 endpoint is reported as `unsupported` without silent pass. |",
            "| `downgraded_from_hybrid.json` | `downgraded` | `true` | `classical` | `false` | `classical` | `false` | Fallback from required/expected hybrid ML-KEM to `X25519` fails policy check. |",
            "| `downgraded_tls12_legacy.json` | `downgraded` | `false` | `classical` | `false` | `classical` | `false` | TLS 1.2 negotiation violates the TLS 1.3 minimum floor and fails with explicit downgrade reason. |",
            "| `unknown_static_https_only.json` | `unknown` | `false` | `unknown` | `false` | `classical` | `false` | HTTPS-only, SSE-S3, and green offline CI never fabricate TLS 1.3 or PQ compliance. |",
            "",
            "## 7. Optional Narrow Live Pilot (NOT RUN / UNAUTHORIZED)",
            "",
            f"- **Execution status:** `executed={str(pilot['executed']).lower()}`, `authorized={str(pilot['authorized']).lower()}` (zero live AWS calls or spend performed).",
            f"- **Candidate pilot target:** `{pilot['candidate_lab']}` (reusing the existing Issue #1 qualification path with `--sandbox-confirm yes-sandbox`, `--allowed-account-id <12-digit>`, bounded run ID, and independent 3-valued `verify_clean` teardown).",
            f"- **Estimated sandbox cost if separately authorized:** {pilot['estimated_cost_note']}",
            "- **Independently observable evidence to capture if authorized:**",
        ]
    )
    for item in pilot["observable_evidence_requirements"]:
        lines.append(f"  - {item}")

    lines.extend(
        [
            "",
            "## 8. Re-evaluation Triggers",
            "",
            "Re-audit `policies/pq_trust_inventory.json` and regenerate this document whenever any of the following occurs:",
            "",
        ]
    )
    for trig in inventory["re_evaluation_triggers"]:
        lines.append(f"- {trig}")

    lines.append("")
    return "\n".join(lines)


def cmd_audit(args: argparse.Namespace) -> int:
    report = audit_inventory(Path(args.inventory))
    print(json.dumps(report, indent=2))
    if args.strict and not report["passed"]:
        return 1
    return 0


def cmd_evaluate_receipt(args: argparse.Namespace) -> int:
    receipt = json.loads(Path(args.receipt).read_text(encoding="utf-8"))
    result = evaluate_pq_receipt(receipt)
    print(json.dumps(result, indent=2))
    if args.require_compliant and result["tls_kex"]["outcome"] != "known_compliant":
        return 1
    return 0


def cmd_render_markdown(args: argparse.Namespace) -> int:
    inventory = load_inventory(Path(args.inventory))
    md = render_markdown(inventory)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
        print(json.dumps({"rendered": str(out_path), "hops": len(inventory["hops"])}, indent=2))
    else:
        print(md)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline post-quantum trust inventory auditor and receipt evaluator ($0 AWS spend)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="Audit policies/pq_trust_inventory.json against all labs and invariants.")
    p_audit.add_argument("--inventory", default=str(DEFAULT_INVENTORY_PATH))
    p_audit.add_argument("--strict", action="store_true")
    p_audit.set_defaults(func=cmd_audit)

    p_eval = sub.add_parser("evaluate-receipt", help="Evaluate an offline or observed PQ receipt JSON fixture.")
    p_eval.add_argument("receipt", help="Path to JSON receipt fixture.")
    p_eval.add_argument("--require-compliant", action="store_true")
    p_eval.set_defaults(func=cmd_evaluate_receipt)

    p_md = sub.add_parser("render-markdown", help="Render docs/PQ_TRUST_INVENTORY.md from JSON inventory.")
    p_md.add_argument("--inventory", default=str(DEFAULT_INVENTORY_PATH))
    p_md.add_argument("--out", default="")
    p_md.set_defaults(func=cmd_render_markdown)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
