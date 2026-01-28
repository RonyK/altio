"""altio - AI DataLoader for multiple storage backends.

altio is a unified data loader for loading AI datasets from various
storage providers (S3, GCS, Azure, Local filesystem, etc.).

Features:
    - Pluggable storage architecture
    - LeRobot dataset format support
    - Manifest-based URL access (no ListBucket required)
    - Local disk caching
    - Lazy loading for large datasets

Installation:
    pip install altio              # Core features
    pip install altio[s3]          # S3 support
    pip install altio[lerobot]     # LeRobot format
    pip install altio[all]         # All features

Quick Start:
    >>> from altio.backends import StorageBackendFactory, StorageConfig
    >>>
    >>> # Create backend from config
    >>> config = StorageConfig(
    ...     backend_type="s3",
    ...     bucket="my-bucket",
    ...     prefix="datasets/pusht",
    ... )
    >>> backend = StorageBackendFactory.create(config)
    >>>
    >>> # Or use URL/Manifest
    >>> config = StorageConfig(
    ...     backend_type="http",
    ...     manifest_url="https://bucket.s3.amazonaws.com/manifest.json",
    ... )
    >>> backend = StorageBackendFactory.create(config)

LeRobot Dataset:
    >>> from altio.backends import S3Boto3Backend
    >>> from altio.lerobot import LeRobotDataset
    >>>
    >>> backend = S3Boto3Backend(bucket="my-bucket", prefix="datasets/pusht")
    >>> dataset = LeRobotDataset(repo_id="pusht", storage_backend=backend)
    >>> sample = dataset[0]
"""

from altio.backends.base import StorageBackend
from altio.backends.factory import StorageBackendFactory, StorageConfig
from altio.cache.local import LocalCache
from altio.manifest.loader import ManifestLoader

__version__ = "0.1.0"

__all__ = [
    "StorageBackend",
    "StorageBackendFactory",
    "StorageConfig",
    "ManifestLoader",
    "LocalCache",
]
