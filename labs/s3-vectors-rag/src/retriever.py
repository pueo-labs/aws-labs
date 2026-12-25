"""S3 Vectors semantic retrieval engine + deterministic local cosine simulator."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "protocols.json"
TOKEN_RE = re.compile(r"[a-z0-9]+")


def deterministic_embed(text: str, dim: int = 64) -> list[float]:
    """Deterministic unit-normalized hashed bag-of-tokens embedding for offline testing."""
    vec = [0.0] * dim
    tokens = TOKEN_RE.findall(text.lower())
    for tok in tokens:
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % dim
        sign = 1.0 if (digest[2] % 2 == 0) else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def cosine_distance(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return round(1.0 - max(-1.0, min(1.0, dot)), 6)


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
    idx = build_offline_index()
    query = str(event.get("query", ""))
    filt = event.get("filter") or {"status": "active", "confidentiality": "approved_investigator"}
    hits = idx.query_vectors(deterministic_embed(query, dim=64), top_k=int(event.get("top_k", 3)), metadata_filter=filt)
    return {"mode": "offline_local_index", "hits": hits}
