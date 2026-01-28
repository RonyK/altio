"""Storage backend factory.

This module provides a factory pattern implementation for creating storage
backends based on configuration, enabling runtime backend selection.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Type

from altio.backends.base import StorageBackend


@dataclass
class StorageConfig:
    """Configuration for storage backend creation.

    Attributes:
        backend_type: Backend type identifier ("s3", "http", "local")
        bucket: S3/GCS/Azure bucket or container name (for s3 backend)
        prefix: Dataset path prefix (for s3 backend)
        aws_access_key_id: AWS credentials (optional, for s3 backend)
        aws_secret_access_key: AWS credentials (optional, for s3 backend)
        region_name: AWS region (for s3 backend)
        manifest_url: Manifest file URL (for http backend)
        manifest_dict: Pre-loaded manifest dictionary (for http backend)
        base_url: Base URL for direct access (for http backend)
        root_dir: Root directory path (for local backend)
        extra: Additional backend-specific options
    """

    backend_type: str

    # S3 backend options
    bucket: Optional[str] = None
    prefix: Optional[str] = None
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    region_name: str = "us-east-1"

    # HTTP backend options
    manifest_url: Optional[str] = None
    manifest_dict: Optional[dict] = None
    base_url: Optional[str] = None

    # Local backend options
    root_dir: Optional[str] = None

    # Extra options for custom backends
    extra: dict[str, Any] = field(default_factory=dict)


class StorageBackendFactory:
    """Factory for creating storage backends.

    This factory enables configuration-driven backend creation, allowing
    users to switch between storage providers without code changes.

    Built-in backends:
        - "s3" or "s3_boto3": S3Boto3Backend
        - "http" or "http_url": HttpUrlBackend
        - "local": LocalFileSystemBackend

    Custom backends can be registered using register_backend().

    Example:
        >>> config = StorageConfig(
        ...     backend_type="s3",
        ...     bucket="my-bucket",
        ...     prefix="datasets/pusht",
        ... )
        >>> backend = StorageBackendFactory.create(config)

        >>> # Or from dictionary
        >>> backend = StorageBackendFactory.create_from_dict({
        ...     "backend_type": "http",
        ...     "manifest_url": "https://example.com/manifest.json",
        ... })
    """

    _backends: dict[str, Type[StorageBackend] | Callable[..., StorageBackend]] = {}

    @classmethod
    def register_backend(
        cls,
        name: str,
        backend_class: Type[StorageBackend] | Callable[..., StorageBackend],
    ) -> None:
        """Register a custom backend.

        Args:
            name: Backend type identifier
            backend_class: Backend class or factory function

        Example:
            >>> StorageBackendFactory.register_backend("gcs", GCSBackend)
        """
        cls._backends[name.lower()] = backend_class

    @classmethod
    def create(cls, config: StorageConfig) -> StorageBackend:
        """Create a backend from configuration.

        Args:
            config: Storage configuration

        Returns:
            Configured StorageBackend instance

        Raises:
            ValueError: If backend_type is unsupported or required params missing
        """
        backend_type = config.backend_type.lower()

        # Check for custom registered backend first
        if backend_type in cls._backends:
            backend_class = cls._backends[backend_type]
            # Try to instantiate with config as kwargs
            return backend_class(**config.extra)

        # Built-in backends
        if backend_type in ("s3", "s3_boto3"):
            return cls._create_s3_backend(config)
        elif backend_type in ("http", "http_url", "url"):
            return cls._create_http_backend(config)
        elif backend_type == "local":
            return cls._create_local_backend(config)
        else:
            available = list(cls._backends.keys()) + ["s3", "http", "local"]
            raise ValueError(
                f"Unsupported backend type: {config.backend_type}. "
                f"Available: {', '.join(available)}"
            )

    @classmethod
    def _create_s3_backend(cls, config: StorageConfig) -> StorageBackend:
        """Create S3Boto3Backend."""
        if not config.bucket:
            raise ValueError("S3 backend requires 'bucket' parameter")

        from altio.backends.s3_boto3 import S3Boto3Backend

        return S3Boto3Backend(
            bucket=config.bucket,
            prefix=config.prefix or "",
            aws_access_key_id=config.aws_access_key_id,
            aws_secret_access_key=config.aws_secret_access_key,
            region_name=config.region_name,
        )

    @classmethod
    def _create_http_backend(cls, config: StorageConfig) -> StorageBackend:
        """Create HttpUrlBackend."""
        if not any([config.manifest_url, config.manifest_dict, config.base_url]):
            raise ValueError(
                "HTTP backend requires 'manifest_url', 'manifest_dict', "
                "or 'base_url' parameter"
            )

        from altio.backends.http_url import HttpUrlBackend

        return HttpUrlBackend(
            manifest_url=config.manifest_url,
            manifest_dict=config.manifest_dict,
            base_url=config.base_url,
        )

    @classmethod
    def _create_local_backend(cls, config: StorageConfig) -> StorageBackend:
        """Create LocalFileSystemBackend."""
        if not config.root_dir:
            raise ValueError("Local backend requires 'root_dir' parameter")

        from altio.backends.local import LocalFileSystemBackend

        return LocalFileSystemBackend(base_path=config.root_dir)

    @classmethod
    def create_from_dict(cls, config_dict: dict[str, Any]) -> StorageBackend:
        """Create a backend from a dictionary.

        This is a convenience method for creating backends from configuration
        files (YAML, JSON, etc.).

        Args:
            config_dict: Configuration dictionary

        Returns:
            Configured StorageBackend instance

        Example:
            >>> import yaml
            >>> with open("config.yaml") as f:
            ...     config = yaml.safe_load(f)
            >>> backend = StorageBackendFactory.create_from_dict(config["storage"])
        """
        # Extract known fields for StorageConfig
        known_fields = {
            "backend_type",
            "bucket",
            "prefix",
            "aws_access_key_id",
            "aws_secret_access_key",
            "region_name",
            "manifest_url",
            "manifest_dict",
            "base_url",
            "root_dir",
        }

        # Separate known and extra fields
        config_kwargs = {}
        extra = {}

        for key, value in config_dict.items():
            if key in known_fields:
                config_kwargs[key] = value
            else:
                extra[key] = value

        if extra:
            config_kwargs["extra"] = extra

        config = StorageConfig(**config_kwargs)
        return cls.create(config)

    @classmethod
    def list_backends(cls) -> list[str]:
        """List available backend types.

        Returns:
            List of backend type identifiers
        """
        builtin = ["s3", "http", "local"]
        custom = list(cls._backends.keys())
        return builtin + [b for b in custom if b not in builtin]
