"""Storage backends for altio.

This module provides pluggable storage backends for accessing datasets
from various providers (S3, HTTP/URL, Local filesystem, etc.).

The architecture follows the Strategy Pattern, allowing runtime selection
of the appropriate backend based on environment and permissions.

Example:
    >>> from altio.backends import StorageBackendFactory, StorageConfig
    >>>
    >>> # Create S3 backend
    >>> config = StorageConfig(
    ...     backend_type="s3",
    ...     bucket="my-bucket",
    ...     prefix="datasets/pusht",
    ... )
    >>> backend = StorageBackendFactory.create(config)
    >>>
    >>> # Or use directly
    >>> from altio.backends import S3Boto3Backend
    >>> backend = S3Boto3Backend(bucket="my-bucket", prefix="datasets/pusht")
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from altio.backends.base import StorageBackend
from altio.backends.factory import StorageBackendFactory, StorageConfig

if TYPE_CHECKING:
    from altio.backends.http_url import HttpUrlBackend
    from altio.backends.local import LocalFileSystemBackend
    from altio.backends.s3_boto3 import S3Boto3Backend

__all__ = [
    "StorageBackend",
    "StorageConfig",
    "StorageBackendFactory",
    "S3Boto3Backend",
    "HttpUrlBackend",
    "LocalFileSystemBackend",
]


def __getattr__(name: str):
    """Lazy import for optional backends."""
    if name == "S3Boto3Backend":
        from altio.backends.s3_boto3 import S3Boto3Backend

        return S3Boto3Backend
    elif name == "HttpUrlBackend":
        from altio.backends.http_url import HttpUrlBackend

        return HttpUrlBackend
    elif name == "LocalFileSystemBackend":
        from altio.backends.local import LocalFileSystemBackend

        return LocalFileSystemBackend
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
