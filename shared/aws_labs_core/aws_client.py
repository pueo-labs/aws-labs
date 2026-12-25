"""Shared production-pilot botocore client configuration helpers ($0 AWS spend offline)."""

from __future__ import annotations

from typing import Any


def default_boto_config(
    *,
    connect_timeout: int = 5,
    read_timeout: int = 15,
    max_attempts: int = 3,
) -> Any:
    """Return a bounded botocore Config with standard adaptive retries for Lambda/pilot safety."""
    from botocore.config import Config

    return Config(
        connect_timeout=connect_timeout,
        read_timeout=read_timeout,
        retries={"mode": "standard", "max_attempts": max_attempts},
    )
