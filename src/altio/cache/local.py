"""Local disk cache using diskcache.

This module provides a disk-based LRU cache for storing downloaded files
locally, reducing network I/O for frequently accessed data.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any, Optional

from diskcache import Cache

logger = logging.getLogger(__name__)


class LocalCache:
    """Local filesystem LRU cache using diskcache.

    This cache stores downloaded files on disk with automatic LRU eviction
    when the size limit is reached. It's designed for caching dataset files
    to minimize repeated downloads.

    Features:
        - Automatic LRU eviction when size limit reached
        - Optional ETag-based cache validation
        - Thread-safe operations
        - Metadata storage for cache entries

    Example:
        >>> cache = LocalCache("~/.cache/altio", max_size_gb=50.0)
        >>> cache.put("meta/info.json", data, metadata={"etag": "abc123"})
        >>> cached_data = cache.get("meta/info.json")
        >>> if cached_data is None:
        ...     # Cache miss, need to download
    """

    def __init__(
        self,
        cache_dir: str | Path,
        max_size_gb: float = 50.0,
    ):
        """Initialize LocalCache.

        Args:
            cache_dir: Directory for cache storage
            max_size_gb: Maximum cache size in gigabytes
        """
        self.cache_dir = Path(cache_dir).expanduser().resolve()
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        max_size_bytes = int(max_size_gb * 1024 * 1024 * 1024)

        self._cache = Cache(
            directory=str(self.cache_dir),
            size_limit=max_size_bytes,
            eviction_policy="least-recently-used",
        )

        logger.debug(
            f"Initialized cache at {self.cache_dir} "
            f"(max: {max_size_gb:.1f} GB)"
        )

    def _make_key(self, path: str) -> str:
        """Generate cache key from file path.

        Uses MD5 hash to handle long paths and special characters.
        """
        return hashlib.md5(path.encode()).hexdigest()

    def _metadata_key(self, path: str) -> str:
        """Generate metadata key for a path."""
        return f"_meta_{self._make_key(path)}"

    def get(self, path: str) -> Optional[bytes]:
        """Get cached data for a path.

        Args:
            path: Relative file path

        Returns:
            Cached bytes data, or None if not cached
        """
        key = self._make_key(path)
        data = self._cache.get(key)

        if data is not None:
            logger.debug(f"Cache HIT: {path}")
        else:
            logger.debug(f"Cache MISS: {path}")

        return data

    def put(
        self,
        path: str,
        data: bytes,
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        """Store data in cache.

        Args:
            path: Relative file path
            data: Bytes data to cache
            metadata: Optional metadata (etag, size, etc.)
        """
        key = self._make_key(path)
        self._cache.set(key, data)

        if metadata:
            meta_key = self._metadata_key(path)
            self._cache.set(meta_key, metadata)

        logger.debug(f"Cached: {path} ({len(data)} bytes)")

    def get_metadata(self, path: str) -> Optional[dict[str, Any]]:
        """Get cached metadata for a path.

        Args:
            path: Relative file path

        Returns:
            Metadata dictionary, or None if not cached
        """
        meta_key = self._metadata_key(path)
        return self._cache.get(meta_key)

    def has(self, path: str) -> bool:
        """Check if path is cached.

        Args:
            path: Relative file path

        Returns:
            True if cached, False otherwise
        """
        key = self._make_key(path)
        return key in self._cache

    def delete(self, path: str) -> bool:
        """Delete cached entry.

        Args:
            path: Relative file path

        Returns:
            True if deleted, False if not found
        """
        key = self._make_key(path)
        meta_key = self._metadata_key(path)

        deleted = self._cache.delete(key)
        self._cache.delete(meta_key)  # Also delete metadata

        if deleted:
            logger.debug(f"Deleted from cache: {path}")

        return deleted

    def clear(self) -> None:
        """Clear all cached data."""
        self._cache.clear()
        logger.info("Cache cleared")

    def is_valid(self, path: str, etag: Optional[str] = None) -> bool:
        """Check if cached entry is still valid.

        Args:
            path: Relative file path
            etag: Expected ETag for validation

        Returns:
            True if cached and valid (ETag matches if provided)
        """
        if not self.has(path):
            return False

        if etag is None:
            return True

        metadata = self.get_metadata(path)
        if metadata is None:
            return False

        cached_etag = metadata.get("etag")
        return cached_etag == etag

    @property
    def size_bytes(self) -> int:
        """Get current cache size in bytes."""
        return self._cache.volume()

    @property
    def size_gb(self) -> float:
        """Get current cache size in gigabytes."""
        return self.size_bytes / (1024**3)

    @property
    def count(self) -> int:
        """Get number of cached items."""
        return len(self._cache)

    def stats(self) -> dict[str, Any]:
        """Get cache statistics.

        Returns:
            Dictionary with size_bytes, size_gb, count, directory
        """
        return {
            "size_bytes": self.size_bytes,
            "size_gb": round(self.size_gb, 2),
            "count": self.count,
            "directory": str(self.cache_dir),
        }

    def __contains__(self, path: str) -> bool:
        """Support 'in' operator."""
        return self.has(path)

    def close(self) -> None:
        """Close the cache."""
        self._cache.close()

    def __enter__(self) -> "LocalCache":
        return self

    def __exit__(self, *args) -> None:
        self.close()
