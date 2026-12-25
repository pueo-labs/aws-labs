"""Real Amazon S3 Vectors + Bedrock Titan Embed v2 handler with offline cosine simulator."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import ClientError

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "protocols.json"
if not FIXTURE_PATH.exists():
    FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "protocols.json"

TOKEN_RE = re.compile(r"[a-z0-9]+")
DEFAULT_EMBED_MODEL = "amazon.titan-embed-text-v2:0"


def deterministic_embed(text: str, dim: int = 64) -> list[float]:
    """Deterministic unit-normalized hashed bag-of-tokens embedding for offline testing."""
    vec = [0.0] * dim
    for tok in TOKEN_RE.findall(text.lower()):
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % dim
        sign = 1.0 if (digest[2] % 2 == 0) else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def cosine_distance(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return round(1.0 - max(-1.0, min(1.0, dot)), 6)


def embed_text_bedrock(
    text: str,
    *,
    bedrock_client: Any,
    model_id: str = DEFAULT_EMBED_MODEL,
    dimensions: int = 1024,
) -> list[float]:
    """Invoke real Amazon Bedrock Titan Text Embeddings v2 via bedrock-runtime."""
    body = json.dumps({"inputText": text, "dimensions": dimensions, "normalize": True}).encode("utf-8")
    resp = bedrock_client.invoke_model(
        modelId=model_id,
        contentType="application/json",
        accept="application/json",
        body=body,
    )
    payload = json.loads(resp["body"].read().decode("utf-8"))
    return [float(x) for x in payload["embedding"]]


def ingest_protocols_live(
    index_arn: str,
    *,
    s3vectors_client: Any,
    bedrock_client: Any,
    dimensions: int = 1024,
) -> int:
    """Embed synthetic clinical protocols with Bedrock and ingest into Amazon S3 Vectors."""
    docs = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    vectors = [
        {
            "key": d["key"],
            "data": {
                "float32": embed_text_bedrock(
                    d["metadata"]["excerpt_text"],
                    bedrock_client=bedrock_client,
                    dimensions=dimensions,
                )
            },
            "metadata": d["metadata"],
        }
        for d in docs
    ]
    s3vectors_client.put_vectors(indexArn=index_arn, vectors=vectors)
    return len(vectors)


def query_protocols_live(
    query: str,
    *,
    index_arn: str,
    metadata_filter: dict[str, Any] | None,
    s3vectors_client: Any,
    bedrock_client: Any,
    top_k: int = 3,
    dimensions: int = 1024,
) -> dict[str, Any]:
    """Query real Amazon S3 Vectors index with metadata filtering."""
    qvec = embed_text_bedrock(query, bedrock_client=bedrock_client, dimensions=dimensions)
    kwargs: dict[str, Any] = {
        "indexArn": index_arn,
        "topK": top_k,
        "queryVector": {"float32": qvec},
        "returnMetadata": True,
        "returnDistance": True,
    }
    if metadata_filter:
        kwargs["filter"] = metadata_filter
    resp = s3vectors_client.query_vectors(**kwargs)
    return {
        "distanceMetric": resp.get("distanceMetric", "cosine"),
        "vectors": resp.get("vectors", []),
    }


def run_live_validation(
    index_arn: str,
    *,
    s3vectors_client: Any,
    bedrock_client: Any,
    dimensions: int = 1024,
) -> list[dict[str, Any]]:
    """Wire-exact live validation against S3 Vectors + Bedrock Titan Embed v2."""
    ingested = ingest_protocols_live(
        index_arn, s3vectors_client=s3vectors_client, bedrock_client=bedrock_client, dimensions=dimensions
    )
    active_filter = {"status": "active", "confidentiality": "approved_investigator"}
    pos = query_protocols_live(
        "oral dose hepatic panel monitoring Day 14",
        index_arn=index_arn,
        metadata_filter=active_filter,
        s3vectors_client=s3vectors_client,
        bedrock_client=bedrock_client,
        top_k=2,
        dimensions=dimensions,
    )
    neg_dsmb = query_protocols_live(
        "unblinded DSMB interim safety cardiac troponin",
        index_arn=index_arn,
        metadata_filter=active_filter,
        s3vectors_client=s3vectors_client,
        bedrock_client=bedrock_client,
        top_k=3,
        dimensions=dimensions,
    )
    non_filterable_rejected = False
    try:
        query_protocols_live(
            "Cohort B",
            index_arn=index_arn,
            metadata_filter={"excerpt_text": "Cohort B"},
            s3vectors_client=s3vectors_client,
            bedrock_client=bedrock_client,
            top_k=1,
            dimensions=dimensions,
        )
    except ClientError:
        non_filterable_rejected = True

    top_keys = [v["key"] for v in pos["vectors"]]
    dsmb_keys = [v["key"] for v in neg_dsmb["vectors"]]
    return [
        {"id": "live_s3vectors_ingest_and_active_top1", "pass": ingested == 4 and top_keys[:1] == ["PROT-ONC-301-DOSING"], "detail": {"ingested": ingested, "top_keys": top_keys}},
        {"id": "live_s3vectors_filter_blocks_dsmb_and_retired", "pass": "PROT-CARD-204-BIOMARKER" not in dsmb_keys and "PROT-ONC-109-RETIRED" not in dsmb_keys, "detail": {"returned_keys": dsmb_keys}},
        {"id": "live_s3vectors_non_filterable_key_rejected", "pass": non_filterable_rejected},
    ]


class LocalS3VectorsIndex:
    """Offline mirror of Amazon S3 Vectors PutVectors + QueryVectors with metadata filtering."""

    NON_FILTERABLE_KEYS = {"excerpt_text", "citation_url"}

    def __init__(self, dimension: int = 64) -> None:
        self.dimension = dimension
        self._records: dict[str, dict[str, Any]] = {}

    def put_vectors(self, vectors: list[dict[str, Any]]) -> int:
        for item in vectors:
            vals = item["data"]["float32"]
            if len(vals) != self.dimension:
                raise ValueError(f"Expected vector dimension {self.dimension}, got {len(vals)}")
            self._records[item["key"]] = {
                "key": item["key"],
                "vector": list(vals),
                "metadata": dict(item.get("metadata") or {}),
            }
        return len(vectors)

    def query_vectors(
        self,
        query_vector: list[float],
        *,
        top_k: int = 3,
        metadata_filter: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if metadata_filter:
            for fk in metadata_filter:
                if fk in self.NON_FILTERABLE_KEYS:
                    raise ValueError(f"Cannot filter on non-filterable metadata key '{fk}'")
        scored: list[dict[str, Any]] = []
        for rec in self._records.values():
            if metadata_filter and any(rec["metadata"].get(k) != v for k, v in metadata_filter.items()):
                continue
            dist = cosine_distance(query_vector, rec["vector"])
            scored.append({"key": rec["key"], "distance": dist, "metadata": rec["metadata"]})
        scored.sort(key=lambda r: r["distance"])
        return scored[:top_k]


def build_offline_index() -> LocalS3VectorsIndex:
    idx = LocalS3VectorsIndex(dimension=64)
    docs = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    vectors = [
        {
            "key": d["key"],
            "data": {"float32": deterministic_embed(d["metadata"]["excerpt_text"], dim=64)},
            "metadata": d["metadata"],
        }
        for d in docs
    ]
    idx.put_vectors(vectors)
    return idx


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """Dual-mode Lambda handler: uses live S3 Vectors + Bedrock when VECTOR_INDEX_ARN is configured."""
    index_arn = os.environ.get("VECTOR_INDEX_ARN", "").strip()
    query = str(event.get("query", ""))
    filt = event.get("filter") or {"status": "active", "confidentiality": "approved_investigator"}
    top_k = int(event.get("top_k", 3))

    if index_arn and not event.get("force_offline"):
        region = os.environ.get("AWS_REGION", "us-west-2")
        s3v = boto3.client("s3vectors", region_name=region)
        brk = boto3.client("bedrock-runtime", region_name=region)
        if event.get("action") == "ingest":
            count = ingest_protocols_live(index_arn, s3vectors_client=s3v, bedrock_client=brk)
            return {"mode": "live_s3vectors", "ingested": count}
        res = query_protocols_live(
            query, index_arn=index_arn, metadata_filter=filt, s3vectors_client=s3v, bedrock_client=brk, top_k=top_k
        )
        return {"mode": "live_s3vectors", **res}

    idx = build_offline_index()
    hits = idx.query_vectors(deterministic_embed(query, dim=64), top_k=top_k, metadata_filter=filt)
    return {"mode": "offline_local_index", "hits": hits}
